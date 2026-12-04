# Copyright © 2026 Joel Kagoro. Licensed under Apache-2.0; see LICENSE and NOTICE.
"""Privacy-preserving aggregate KIN-SYS download and deployment metrics.

Place this service behind a trusted CDN/reverse proxy. The proxy must overwrite
the configured country header using its own GeoIP result and strip client-supplied
copies. This service never reads, stores, or logs client IP addresses or user IDs.
A download event is accepted only from the download gateway after its transfer
stream completes; direct GitHub downloads bypass this service and are not counted.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import sqlite3
from datetime import datetime, timezone
from contextlib import contextmanager
from typing import Any, Callable
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError
from urllib.parse import parse_qs

_ID = re.compile(r"^[A-Z0-9][A-Z0-9._:-]{5,95}$")
_TOKEN_ENV = "KIN_SYS_TELEMETRY_INGEST_TOKEN"
_ADMIN_ENV = "KIN_SYS_TELEMETRY_ADMIN_TOKEN"
_GEO_HEADER_ENV = "KIN_SYS_TELEMETRY_GEO_HEADER"
_ALLOWED_FAMILIES = {"personal", "enterprise", "institutional", "sovereign"}


class TelemetryStore:
    def __init__(self, database: str):
        self.database = database
        os.makedirs(os.path.dirname(os.path.abspath(database)), exist_ok=True)
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS download_aggregate (
                    day_utc TEXT NOT NULL, country_code TEXT NOT NULL,
                    package_family TEXT NOT NULL, version TEXT NOT NULL,
                    completed_downloads INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY(day_utc,country_code,package_family,version)
                );
                CREATE TABLE IF NOT EXISTS deployment_registry (
                    deployment_id TEXT PRIMARY KEY, country_code TEXT NOT NULL,
                    package_family TEXT NOT NULL, version TEXT NOT NULL,
                    status TEXT NOT NULL, first_seen_day TEXT NOT NULL,
                    last_seen_day TEXT NOT NULL
                );
            """)
            db.execute("PRAGMA journal_mode=WAL")

    def connect(self):
        db = sqlite3.connect(self.database, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    @contextmanager
    def connection(self):
        db = self.connect()
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def today() -> str:
        return datetime.now(timezone.utc).date().isoformat()

    def record_completed_download(self, country: str, family: str, version: str) -> None:
        day = self.today()
        with self.connection() as db:
            db.execute("""INSERT INTO download_aggregate VALUES (?,?,?,?,1)
                ON CONFLICT(day_utc,country_code,package_family,version)
                DO UPDATE SET completed_downloads=completed_downloads+1""",
                (day, country, family, version))

    def register_deployment(self, deployment_id: str, country: str, family: str, version: str) -> None:
        day = self.today()
        with self.connection() as db:
            db.execute("""INSERT INTO deployment_registry
                VALUES (?,?,?,?, 'ACTIVE', ?, ?)
                ON CONFLICT(deployment_id) DO UPDATE SET
                country_code=excluded.country_code, package_family=excluded.package_family,
                version=excluded.version, status='ACTIVE', last_seen_day=excluded.last_seen_day""",
                (deployment_id, country, family, version, day, day))

    def metrics(self) -> dict[str, Any]:
        with self.connection() as db:
            downloads = [dict(row) for row in db.execute("""SELECT day_utc,country_code,package_family,version,
                SUM(completed_downloads) AS completed_downloads FROM download_aggregate
                GROUP BY day_utc,country_code,package_family,version ORDER BY day_utc DESC,country_code""")]
            deployments = [dict(row) for row in db.execute("""SELECT country_code,package_family,version,status,
                COUNT(*) AS deployments FROM deployment_registry
                GROUP BY country_code,package_family,version,status ORDER BY country_code,package_family""")]
            totals = db.execute("SELECT COUNT(*) AS total FROM deployment_registry").fetchone()["total"]
            download_total = db.execute("SELECT COALESCE(SUM(completed_downloads),0) AS total FROM download_aggregate").fetchone()["total"]
        return {"completed_downloads_total": download_total, "registered_deployments_total": totals,
                "downloads_by_day_country_package_version": downloads,
                "deployments_by_country_package_version_status": deployments,
                "privacy": "No user identities or client IP addresses are stored."}


class TelemetryApplication:
    def __init__(self, store: TelemetryStore, ingest_token: str, admin_token: str,
                 geo_header: str = "HTTP_CF_IPCOUNTRY", download_manifest: dict[str, str] | None = None):
        self.store = store
        self.ingest_token = ingest_token
        self.admin_token = admin_token
        if not re.fullmatch(r"HTTP_[A-Z0-9_]+", geo_header):
            raise ValueError("Geo header must be a WSGI HTTP_* header name.")
        self.geo_header = geo_header
        self.download_manifest = download_manifest or {}

    @staticmethod
    def response(start: Callable, status: int, payload: dict[str, Any]):
        body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
        phrase = {200: "OK", 201: "Created", 400: "Bad Request", 403: "Forbidden",
                  404: "Not Found", 405: "Method Not Allowed", 413: "Payload Too Large",
                  422: "Unprocessable Entity", 500: "Internal Server Error"}.get(status, "Error")
        start(f"{status} {phrase}", [("Content-Type", "application/json"),
              ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
              ("X-Content-Type-Options", "nosniff")])
        return [body]

    @staticmethod
    def read_body(environ: dict[str, Any]) -> dict[str, Any]:
        try:
            length = int(environ.get("CONTENT_LENGTH", ""))
        except ValueError:
            raise ValueError("Content-Length is required.")
        if length < 1 or length > 4096:
            raise OverflowError("Request body must be between 1 and 4096 bytes.")
        if environ.get("CONTENT_TYPE", "").split(";", 1)[0].lower() != "application/json":
            raise ValueError("Content-Type must be application/json.")
        payload = json.loads(environ["wsgi.input"].read(length))
        if not isinstance(payload, dict):
            raise ValueError("JSON object required.")
        return payload

    @staticmethod
    def valid_fields(payload: dict[str, Any], expected: set[str]) -> None:
        if set(payload) != expected:
            raise ValueError("Request fields do not match the endpoint contract.")
        if payload["package_family"] not in _ALLOWED_FAMILIES:
            raise ValueError("Unsupported package family.")
        for field in ("package_family", "version"):
            if not isinstance(payload[field], str) or not 1 <= len(payload[field]) <= 48:
                raise ValueError(f"{field} is invalid.")

    def __call__(self, environ: dict[str, Any], start_response: Callable):
        method, path = environ.get("REQUEST_METHOD", "GET"), environ.get("PATH_INFO", "/")
        if path.startswith("/download/"):
            if method != "GET":
                return self.response(start_response, 405, {"error": "GET required"})
            parts = path.strip("/").split("/")
            if len(parts) != 3:
                return self.response(start_response, 404, {"error": "Unknown download"})
            family, version = parts[1], parts[2]
            target = self.download_manifest.get(f"{family}:{version}")
            if family not in _ALLOWED_FAMILIES or not target:
                return self.response(start_response, 404, {"error": "Package version not found"})
            parsed = urlparse(target)
            if parsed.scheme != "https" or not parsed.netloc:
                return self.response(start_response, 500, {"error": "Download manifest must contain HTTPS asset URLs"})
            try:
                remote = urlopen(Request(target, headers={"User-Agent": "KIN-SYS-Download-Gateway/1.0"}), timeout=90)
            except (HTTPError, URLError, TimeoutError, OSError):
                return self.response(start_response, 502, {"error": "The release asset could not be retrieved"})
            filename = urlparse(target).path.rsplit("/", 1)[-1] or "KIN-SYS-download"
            filename = re.sub(r"[^A-Za-z0-9._-]", "_", filename)[:120]
            headers = [("Content-Type", remote.headers.get("Content-Type", "application/octet-stream")),
                       ("Content-Disposition", f'attachment; filename="{filename}"'),
                       ("Cache-Control", "private, no-store"), ("X-Content-Type-Options", "nosniff")]
            length = remote.headers.get("Content-Length")
            if length and length.isdigit():
                headers.append(("Content-Length", length))
            start_response("200 OK", headers)
            country = environ.get(self.geo_header, "XX").upper()
            if not re.fullmatch(r"[A-Z]{2}", country) or country in {"T1", "A1", "A2"}:
                country = "XX"
            def stream_asset():
                completed = False
                try:
                    while True:
                        chunk = remote.read(1024 * 1024)
                        if not chunk:
                            completed = True
                            break
                        yield chunk
                finally:
                    remote.close()
                if completed:
                    self.store.record_completed_download(country, family, version)
            return stream_asset()
        if path in {"/v1/download-complete", "/v1/deployments/register"}:
            if method != "POST":
                return self.response(start_response, 405, {"error": "POST required"})
            supplied = environ.get("HTTP_AUTHORIZATION", "")
            if not self.ingest_token or not secrets.compare_digest(supplied, "Bearer " + self.ingest_token):
                return self.response(start_response, 403, {"error": "Gateway authentication failed"})
            try:
                payload = self.read_body(environ)
                country = environ.get(self.geo_header, "XX").upper()
                if not re.fullmatch(r"[A-Z]{2}", country) or country in {"T1", "A1", "A2"}:
                    country = "XX"
                if path == "/v1/download-complete":
                    self.valid_fields(payload, {"package_family", "version"})
                    self.store.record_completed_download(country, payload["package_family"], payload["version"])
                    return self.response(start_response, 201, {"recorded": True})
                self.valid_fields(payload, {"deployment_id", "package_family", "version"})
                deployment_id = payload["deployment_id"]
                if not isinstance(deployment_id, str) or not _ID.fullmatch(deployment_id):
                    raise ValueError("deployment_id is invalid.")
                self.store.register_deployment(deployment_id, country, payload["package_family"], payload["version"])
                return self.response(start_response, 201, {"registered": True})
            except OverflowError as exc:
                return self.response(start_response, 413, {"error": str(exc)})
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                return self.response(start_response, 422, {"error": str(exc)[:200]})
        if path == "/admin/metrics":
            if method != "GET":
                return self.response(start_response, 405, {"error": "GET required"})
            supplied = environ.get("HTTP_AUTHORIZATION", "")
            if not self.admin_token or not secrets.compare_digest(supplied, "Bearer " + self.admin_token):
                return self.response(start_response, 403, {"error": "Administrator authentication failed"})
            return self.response(start_response, 200, self.store.metrics())
        return self.response(start_response, 404, {"error": "Not found"})


def create_app(database: str | None = None) -> TelemetryApplication:
    ingest = os.environ.get(_TOKEN_ENV, "")
    admin = os.environ.get(_ADMIN_ENV, "")
    if len(ingest) < 32 or len(admin) < 32:
        raise RuntimeError("Set separate KIN-SYS telemetry ingest and admin tokens of at least 32 characters.")
    path = database or os.environ.get("KIN_SYS_TELEMETRY_DB", "kin-sys-telemetry.sqlite3")
    try:
        manifest = json.loads(os.environ.get("KIN_SYS_DOWNLOAD_MANIFEST", "{}"))
    except json.JSONDecodeError as exc:
        raise RuntimeError("KIN_SYS_DOWNLOAD_MANIFEST must be valid JSON.") from exc
    if not isinstance(manifest, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in manifest.items()):
        raise RuntimeError("KIN_SYS_DOWNLOAD_MANIFEST must map package:version keys to HTTPS asset URLs.")
    return TelemetryApplication(TelemetryStore(path), ingest, admin,
                                 os.environ.get(_GEO_HEADER_ENV, "HTTP_CF_IPCOUNTRY"), manifest)
