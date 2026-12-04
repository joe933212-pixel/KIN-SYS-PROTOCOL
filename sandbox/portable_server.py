#!/usr/bin/env python3
"""Loopback-only portable KIN-SYS reference runtime with first-run onboarding."""
from __future__ import annotations

import ipaddress
import json
import os
import sys
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote
from wsgiref.simple_server import make_server

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL_REFERENCE = ROOT / "protocol-reference"
WEB_ROOT = Path(__file__).resolve().parent / "web"
if str(PROTOCOL_REFERENCE) not in sys.path:
    sys.path.insert(0, str(PROTOCOL_REFERENCE))

from http_service import create_app  # noqa: E402
from protocol_pipeline import KinSysProtocolPipeline  # noqa: E402
from deployment_onboarding import DeploymentOnboarding  # noqa: E402

MAX_ONBOARDING_BODY = 16 * 1024


class PortableSandboxApplication:
    """Serve first-run onboarding and delegate protocol routes to the local API."""

    def __init__(self, api_app: Any, onboarding: DeploymentOnboarding, web_root: Path = WEB_ROOT):
        self.api_app = api_app
        self.onboarding = onboarding
        self.web_root = web_root.resolve()

    def close(self) -> None:
        self.api_app.close()

    @staticmethod
    def _json(start_response: Callable, status: int, payload: dict[str, Any]):
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
        phrase = {200: "OK", 201: "Created", 400: "Bad Request", 404: "Not Found",
                  405: "Method Not Allowed", 413: "Payload Too Large", 415: "Unsupported Media Type",
                  422: "Unprocessable Entity", 500: "Internal Server Error"}.get(status, "Error")
        start_response(f"{status} {phrase}", [
            ("Content-Type", "application/json; charset=utf-8"),
            ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
            ("X-Content-Type-Options", "nosniff"),
        ])
        return [body]

    @staticmethod
    def _read_json(environ: dict[str, Any]) -> dict[str, Any]:
        if environ.get("CONTENT_TYPE", "").split(";", 1)[0].strip().lower() != "application/json":
            raise ValueError("Content-Type must be application/json.")
        try:
            length = int(environ.get("CONTENT_LENGTH", ""))
        except (TypeError, ValueError):
            raise ValueError("A valid Content-Length is required.")
        if length < 0:
            raise ValueError("Content-Length must not be negative.")
        if length > MAX_ONBOARDING_BODY:
            raise OverflowError("Onboarding request is too large.")
        raw = environ["wsgi.input"].read(length)
        if len(raw) != length:
            raise ValueError("Incomplete request body.")
        payload = json.loads(raw.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Request body must be a JSON object.")
        return payload

    def __call__(self, environ: dict[str, Any], start_response: Callable):
        path = environ.get("PATH_INFO", "/")
        method = environ.get("REQUEST_METHOD", "GET").upper()

        if path in {"/", "/dashboard"}:
            if method != "GET":
                return self._json(start_response, 405, {"error": {"code": "METHOD_NOT_ALLOWED", "message": "Use GET for the workspace."}})
            if not self.onboarding.status()["onboarded"]:
                start_response("302 Found", [("Location", "/onboarding"), ("Cache-Control", "no-store"), ("Content-Length", "0")])
                return [b""]
            if path == "/":
                start_response("302 Found", [("Location", "/dashboard"), ("Cache-Control", "no-store"), ("Content-Length", "0")])
                return [b""]
            return self._static("index.html", start_response)

        if path.startswith("/protocol/") and not self.onboarding.status()["onboarded"]:
            return self._json(start_response, 403, {"error": {"code": "ONBOARDING_REQUIRED", "message": "Complete local deployment onboarding before using protocol routes."}})
        if path == "/onboarding" and method == "GET":
            return self._static("onboarding.html", start_response)

        if path.startswith("/onboarding/"):
            if method == "GET" and path == "/onboarding/status":
                return self._json(start_response, 200, self.onboarding.status())
            if method != "POST":
                return self._json(start_response, 405, {"error": {"code": "METHOD_NOT_ALLOWED", "message": "Use POST for onboarding actions."}})
            try:
                payload = self._read_json(environ)
                if path == "/onboarding/institution":
                    result = self.onboarding.save_institution(payload)
                elif path == "/onboarding/minah":
                    result = self.onboarding.register_minah(payload)
                elif path == "/onboarding/activate":
                    if payload:
                        raise ValueError("Activation does not accept request fields.")
                    result = self.onboarding.activate()
                else:
                    return self._json(start_response, 404, {"error": {"code": "NOT_FOUND", "message": "Unknown onboarding action."}})
                return self._json(start_response, 200, result)
            except OverflowError as exc:
                return self._json(start_response, 413, {"error": {"code": "REQUEST_TOO_LARGE", "message": str(exc)}})
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                return self._json(start_response, 422, {"error": {"code": "ONBOARDING_VALIDATION", "message": str(exc)[:240]}})
            except Exception:
                return self._json(start_response, 500, {"error": {"code": "ONBOARDING_ERROR", "message": "The onboarding action could not be completed."}})

        if path == "/deployment/status" and method == "GET":
            return self._json(start_response, 200, self.onboarding.status())
        if path == "/deployment/key/rotate" and method == "POST":
            auth = environ.get("HTTP_AUTHORIZATION", "")
            supplied = auth[7:] if auth.startswith("Bearer ") else ""
            if not self.onboarding.verify_key(supplied):
                return self._json(start_response, 403, {"error": {"code": "DEPLOYMENT_KEY_INVALID", "message": "A valid active deployment key is required."}})
            try:
                payload = self._read_json(environ)
                if payload:
                    raise ValueError("Key rotation does not accept request fields.")
                return self._json(start_response, 200, self.onboarding.rotate_key())
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                return self._json(start_response, 422, {"error": {"code": "KEY_ROTATION_VALIDATION", "message": str(exc)[:200]}})
            except Exception:
                return self._json(start_response, 500, {"error": {"code": "KEY_ROTATION_ERROR", "message": "The deployment key could not be rotated."}})

        return self.api_app(environ, start_response)

    def _static(self, filename: str, start_response: Callable):
        file_path = (self.web_root / filename).resolve()
        if self.web_root not in file_path.parents or not file_path.is_file():
            body = b"Onboarding or dashboard assets are missing."
            start_response("503 Service Unavailable", [
                ("Content-Type", "text/plain; charset=utf-8"),
                ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
            ])
            return [body]
        body = file_path.read_bytes()
        start_response("200 OK", [
            ("Content-Type", "text/html; charset=utf-8"),
            ("Content-Length", str(len(body))),
            ("Cache-Control", "no-store"),
            ("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'"),
            ("X-Content-Type-Options", "nosniff"),
            ("Referrer-Policy", "no-referrer"),
            ("X-Frame-Options", "DENY"),
        ])
        return [body]


def create_sandbox_app(data_dir: str | Path | None = None) -> PortableSandboxApplication:
    """Create a persistent local instance using synthetic protocol adapters."""
    folder = Path(data_dir) if data_dir is not None else Path(
        os.environ.get("KIN_SYS_SANDBOX_DATA_DIR", ROOT / "sandbox-data")
    )
    folder = folder.expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(folder, 0o700)
    except OSError:
        pass

    pipeline = KinSysProtocolPipeline(
        cee_database=str(folder / "cee.sqlite3"),
        ivm_database=str(folder / "ivm.sqlite3"),
    )
    api_app = create_app(
        pipeline=pipeline,
        ingress_database=str(folder / "ingress.sqlite3"),
        allow_unauthenticated_loopback=True,
    )
    for database in (folder / "cee.sqlite3", folder / "ivm.sqlite3", folder / "ingress.sqlite3"):
        if database.exists():
            try:
                os.chmod(database, 0o600)
            except OSError:
                pass
    onboarding = DeploymentOnboarding(folder / "deployment.sqlite3")
    return PortableSandboxApplication(api_app, onboarding)


def main() -> None:
    host = "127.0.0.1"
    try:
        port = int(os.environ.get("KIN_SYS_SANDBOX_PORT", "8765"))
    except ValueError as exc:
        raise SystemExit("KIN_SYS_SANDBOX_PORT must be an integer.") from exc
    if not 1 <= port <= 65535:
        raise SystemExit("KIN_SYS_SANDBOX_PORT must be between 1 and 65535.")
    if not ipaddress.ip_address(host).is_loopback:
        raise SystemExit("The portable sandbox must bind to loopback only.")

    data_dir = Path(os.environ.get("KIN_SYS_SANDBOX_DATA_DIR", ROOT / "sandbox-data"))
    app = create_sandbox_app(data_dir)
    print("KIN-SYS PORTABLE REFERENCE DEPLOYMENT")
    print(f"First-run onboarding: http://{host}:{port}/onboarding")
    print(f"Persistent local data: {data_dir.resolve()}")
    print("Mode: synthetic protocol adapters; local SQLite; no external effects.")
    print("Do not expose this service to a network or use real personal/financial data.")
    print("Press Ctrl+C to stop.")
    try:
        with make_server(host, port, app) as server:
            server.serve_forever()
    except OSError as exc:
        raise SystemExit(f"Could not start the local sandbox on {host}:{port}: {exc}") from exc
    except KeyboardInterrupt:
        print("\nStopping KIN-SYS reference deployment.")
    finally:
        app.close()


if __name__ == "__main__":
    main()
