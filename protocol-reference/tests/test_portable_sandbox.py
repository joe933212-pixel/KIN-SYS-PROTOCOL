"""Tests for the removable-drive dashboard wrapper and loopback sandbox app."""
from __future__ import annotations

import io
import json
import tempfile
import unittest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sandbox.portable_server import create_sandbox_app


class PortableSandboxTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="kin-sys-portable-")
        self.addCleanup(self.temp.cleanup)
        self.app = create_sandbox_app(Path(self.temp.name))
        self.addCleanup(self.app.close)

    def request(self, path: str, method: str = "GET", payload=None, headers=None):
        captured = {}
        raw = b"" if payload is None else json.dumps(payload).encode("utf-8")
        environ = {
            "REQUEST_METHOD": method,
            "PATH_INFO": path,
            "CONTENT_LENGTH": str(len(raw)),
            "CONTENT_TYPE": "application/json" if payload is not None else "",
            "REMOTE_ADDR": "127.0.0.1",
            "wsgi.input": io.BytesIO(raw),
        }
        for name, value in (headers or {}).items():
            environ[name] = value

        def start_response(status, headers):
            captured["status"] = int(status.split()[0])
            captured["headers"] = dict(headers)

        body = b"".join(self.app(environ, start_response))
        return captured, body

    def test_first_run_onboarding_is_served_without_external_assets(self):
        response, body = self.request("/onboarding")
        self.assertEqual(response["status"], 200)
        self.assertIn(b"KIN-SYS", body)
        self.assertIn(b"initialise this deployment", body)
        self.assertEqual(response["headers"]["X-Frame-Options"], "DENY")
        self.assertEqual(response["headers"]["Cache-Control"], "no-store")

    def test_root_redirects_to_onboarding_before_activation(self):
        response, _ = self.request("/")
        self.assertEqual(response["status"], 302)
        self.assertEqual(response["headers"]["Location"], "/onboarding")

    def test_api_health_is_delegated_to_reference_service(self):
        response, body = self.request("/system/health")
        self.assertEqual(response["status"], 200)
        payload = json.loads(body)
        self.assertEqual(payload["status"], "ALIVE")
        self.assertEqual(payload["service"], "kin-sys-prototype")

    def test_sandbox_uses_separate_persistent_local_stores(self):
        expected = {"cee.sqlite3", "ivm.sqlite3", "ingress.sqlite3", "deployment.sqlite3"}
        self.assertEqual({p.name for p in Path(self.temp.name).iterdir()}, expected)

    def test_dashboard_rejects_non_get_methods(self):
        response, _ = self.request("/", "POST")
        self.assertEqual(response["status"], 405)

    def _activate_deployment(self):
        onboarding = self.app.onboarding
        onboarding.save_institution({
            "profile": "institutional", "institution_name": "Example Institution",
            "country_code": "UG", "sector": "Financial services",
            "institution_reference": "EXAMPLE-UG-001",
        })
        onboarding.register_minah({
            "minah_name": "Institution MINAH", "minah_mode": "local_reference",
            "minah_authority": "Review trade instructions only",
            "minah_owner_role": "Head of Digital Operations",
            "boundaries": ["May review instructions", "Must not grant authority"],
        })
        return onboarding.activate()["one_time_key"]

    def test_deployment_key_rotation_requires_current_key_and_revokes_previous_key(self):
        old_key = self._activate_deployment()
        denied, _ = self.request("/deployment/key/rotate", "POST", {}, {
            "HTTP_AUTHORIZATION": "Bearer invalid-key",
        })
        self.assertEqual(denied["status"], 403)

        rotated, body = self.request("/deployment/key/rotate", "POST", {}, {
            "HTTP_AUTHORIZATION": "Bearer " + old_key,
        })
        self.assertEqual(rotated["status"], 200)
        result = json.loads(body)
        new_key = result["one_time_key"]
        self.assertNotEqual(new_key, old_key)
        self.assertFalse(self.app.onboarding.verify_key(old_key))
        self.assertTrue(self.app.onboarding.verify_key(new_key))

        old_again, _ = self.request("/deployment/key/rotate", "POST", {}, {
            "HTTP_AUTHORIZATION": "Bearer " + old_key,
        })
        self.assertEqual(old_again["status"], 403)


if __name__ == "__main__":
    unittest.main()
