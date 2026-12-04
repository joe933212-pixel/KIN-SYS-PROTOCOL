# Copyright © 2026 Joel Kagoro. Licensed under Apache-2.0; see LICENSE and NOTICE.
"""Local first-run onboarding and deployment identity for the Windows reference package.

This module is deliberately self-contained and uses only the Python standard library.
The generated bootstrap credential is a random 256-bit bearer secret, not a production
asymmetric signing key. Its plaintext is shown once; only its SHA-256 digest is stored.
Production deployments must replace this local reference mechanism with institution-
controlled asymmetric keys and appropriate TPM/HSM custody.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROFILES = {"personal", "enterprise", "institutional"}
COUNTRIES = {
    "UG": "Uganda", "KE": "Kenya", "TZ": "Tanzania", "RW": "Rwanda",
    "BI": "Burundi", "SS": "South Sudan", "ET": "Ethiopia", "OTHER": "Other",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clean(value: Any, field: str, limit: int = 160) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text.")
    value = value.strip()
    if not value or len(value) > limit or any(ord(c) < 32 for c in value):
        raise ValueError(f"{field} is required and must be no more than {limit} characters.")
    return value


class DeploymentOnboarding:
    """Persist onboarding state and one deployment identity in local SQLite."""

    def __init__(self, database: str | Path, key_file: str | Path):
        self.database = str(database)
        self.key_file = Path(key_file)
        self.key_file.parent.mkdir(parents=True, exist_ok=True)
        Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS onboarding (
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                    deployment_id TEXT NOT NULL UNIQUE,
                    profile TEXT NOT NULL,
                    institution_name TEXT NOT NULL,
                    country_code TEXT NOT NULL,
                    sector TEXT NOT NULL,
                    institution_reference TEXT NOT NULL,
                    minah_name TEXT NOT NULL,
                    minah_mode TEXT NOT NULL,
                    minah_authority TEXT NOT NULL,
                    minah_owner_role TEXT NOT NULL,
                    minah_boundaries TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    activated_at TEXT
                );
                CREATE TABLE IF NOT EXISTS deployment_credential (
                    key_id TEXT PRIMARY KEY,
                    key_digest TEXT NOT NULL,
                    key_fingerprint TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    revoked_at TEXT
                );
            """)
            db.execute("PRAGMA journal_mode=WAL")

    def _connect(self):
        db = sqlite3.connect(self.database, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def status(self) -> dict[str, Any]:
        with self._connect() as db:
            row = db.execute("SELECT * FROM onboarding WHERE singleton=1").fetchone()
            credential = db.execute("SELECT key_id,key_fingerprint,created_at,revoked_at FROM deployment_credential WHERE revoked_at IS NULL ORDER BY created_at DESC LIMIT 1").fetchone()
        if row is None:
            return {"onboarded": False, "step": "institution", "status": "NOT_STARTED",
                    "available_profiles": sorted(PROFILES), "sovereign_package": "SEPARATE_PACKAGE_NOT_INCLUDED"}
        return {"onboarded": row["status"] == "ACTIVE", "step": "complete" if row["status"] == "ACTIVE" else ("activate" if row["status"] == "READY" else "minah"),
                "status": row["status"], "deployment_id": row["deployment_id"], "profile": row["profile"],
                "institution": {"name": row["institution_name"], "country_code": row["country_code"],
                                "sector": row["sector"], "reference": row["institution_reference"]},
                "minah": {"name": row["minah_name"], "mode": row["minah_mode"],
                          "authority": row["minah_authority"], "owner_role": row["minah_owner_role"],
                          "boundaries": json.loads(row["minah_boundaries"])},
                "credential": None if credential is None else dict(credential),
                "sovereign_package": "SEPARATE_PACKAGE_NOT_INCLUDED",
                "limitations": ["Local reference onboarding only; no external identity provider is connected.",
                                "MINAH is registered as a declared institutional agent; live agent connectivity is not configured.",
                                "This package does not contain sovereign deployment capabilities."]}

    def save_institution(self, payload: dict[str, Any]) -> dict[str, Any]:
        profile = _clean(payload.get("profile"), "profile", 24).lower()
        if profile == "sovereign":
            raise ValueError("Sovereign deployment requires its separate authorised package.")
        if profile not in PROFILES:
            raise ValueError("Select a supported package profile: personal, enterprise or institutional.")
        name = _clean(payload.get("institution_name"), "institution_name")
        country = _clean(payload.get("country_code"), "country_code", 8).upper()
        if country not in COUNTRIES:
            raise ValueError("Select a supported country code.")
        sector = _clean(payload.get("sector"), "sector", 80)
        reference = _clean(payload.get("institution_reference"), "institution_reference")
        deployment_id = "KS-DEP-" + uuid.uuid4().hex.upper()
        with self._connect() as db:
            existing = db.execute("SELECT status FROM onboarding WHERE singleton=1").fetchone()
            if existing:
                raise ValueError("This installation already has an onboarding record. Use the deployment administration process to change it.")
            db.execute("""INSERT INTO onboarding VALUES (1,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL)""",
                (deployment_id, profile, name, country, sector, reference, "", "not_connected", "",
                 "", "[]", "IN_PROGRESS", _now()))
        return self.status()

    def register_minah(self, payload: dict[str, Any]) -> dict[str, Any]:
        name = _clean(payload.get("minah_name"), "minah_name")
        mode = _clean(payload.get("minah_mode"), "minah_mode", 32)
        if mode not in {"institution_managed", "local_reference"}:
            raise ValueError("MINAH mode must be institution_managed or local_reference.")
        authority = _clean(payload.get("minah_authority"), "minah_authority")
        owner_role = _clean(payload.get("minah_owner_role"), "minah_owner_role", 100)
        boundaries = payload.get("boundaries")
        if not isinstance(boundaries, list) or not boundaries or len(boundaries) > 20:
            raise ValueError("Provide at least one and no more than 20 authority boundaries.")
        clean_boundaries = [_clean(item, "boundary", 180) for item in boundaries]
        with self._connect() as db:
            row = db.execute("SELECT status FROM onboarding WHERE singleton=1").fetchone()
            if row is None:
                raise ValueError("Complete institution registration first.")
            if row["status"] == "ACTIVE":
                raise ValueError("Onboarding is already active.")
            db.execute("""UPDATE onboarding SET minah_name=?,minah_mode=?,minah_authority=?,
                       minah_owner_role=?,minah_boundaries=?,status='READY' WHERE singleton=1""",
                       (name, mode, authority, owner_role, json.dumps(clean_boundaries)))
        return self.status()

    def activate(self) -> dict[str, Any]:
        with self._connect() as db:
            row = db.execute("SELECT * FROM onboarding WHERE singleton=1").fetchone()
            if row is None or row["status"] != "READY":
                raise ValueError("Complete institution and MINAH onboarding before activation.")
            if self.key_file.exists():
                raise ValueError("A deployment key file already exists. Do not overwrite it automatically.")
            secret = secrets.token_urlsafe(32)
            key_id = "KS-KEY-" + uuid.uuid4().hex.upper()
            digest = hashlib.sha256(secret.encode("utf-8")).hexdigest()
            fingerprint = hashlib.sha256(("KIN-SYS-DEPLOYMENT-KEY:" + secret).encode("utf-8")).hexdigest()
            self.key_file.write_text(secret + "\n", encoding="utf-8")
            try:
                self.key_file.chmod(0o600)
            except OSError:
                pass
            db.execute("""INSERT INTO deployment_credential VALUES (?,?,?,?,NULL)""",
                       (key_id, digest, fingerprint, _now()))
            db.execute("UPDATE onboarding SET status='ACTIVE',activated_at=? WHERE singleton=1", (_now(),))
        result = self.status()
        result["one_time_key"] = secret
        result["key_warning"] = "Copy this key now. It is shown only once. Keep it inside institution-controlled secure storage. This local reference key is not a production signing key."
        return result

    def verify_key(self, supplied: str) -> bool:
        if not isinstance(supplied, str) or not supplied:
            return False
        digest = hashlib.sha256(supplied.encode("utf-8")).hexdigest()
        with self._connect() as db:
            row = db.execute("SELECT key_digest,revoked_at FROM deployment_credential WHERE revoked_at IS NULL ORDER BY created_at DESC LIMIT 1").fetchone()
        return bool(row and row["revoked_at"] is None and secrets.compare_digest(digest, row["key_digest"]))

    def rotate_key(self) -> dict[str, Any]:
        with self._connect() as db:
            row = db.execute("SELECT key_id FROM deployment_credential WHERE revoked_at IS NULL ORDER BY created_at DESC LIMIT 1").fetchone()
            if row is None:
                raise ValueError("Activate the deployment before rotating its key.")
            secret = secrets.token_urlsafe(32)
            key_id = "KS-KEY-" + uuid.uuid4().hex.upper()
            digest = hashlib.sha256(secret.encode("utf-8")).hexdigest()
            fingerprint = hashlib.sha256(("KIN-SYS-DEPLOYMENT-KEY:" + secret).encode("utf-8")).hexdigest()
            db.execute("UPDATE deployment_credential SET revoked_at=? WHERE key_id=?", (_now(), row["key_id"]))
            db.execute("INSERT INTO deployment_credential VALUES (?,?,?,?,NULL)", (key_id, digest, fingerprint, _now()))
            self.key_file.write_text(secret + "\n", encoding="utf-8")
            try: self.key_file.chmod(0o600)
            except OSError: pass
        result = self.status()
        result["one_time_key"] = secret
        result["key_warning"] = "The previous key is no longer valid. Copy this replacement now."
        return result
