import io
import json
import tempfile
import unittest
from pathlib import Path

from telemetry_service import TelemetryStore, TelemetryApplication


class TelemetryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = TelemetryStore(str(Path(self.temp.name) / "metrics.sqlite3"))
        self.app = TelemetryApplication(self.store, "i" * 40, "a" * 40)

    def tearDown(self):
        self.temp.cleanup()

    def call(self, path, payload=None, token="i" * 40, country="UG"):
        raw = json.dumps(payload or {}).encode()
        environ = {"REQUEST_METHOD": "POST" if payload is not None else "GET",
                   "PATH_INFO": path, "CONTENT_TYPE": "application/json",
                   "CONTENT_LENGTH": str(len(raw)), "wsgi.input": io.BytesIO(raw),
                   "HTTP_AUTHORIZATION": "Bearer " + token, "HTTP_CF_IPCOUNTRY": country}
        captured = {}
        def start(status, headers): captured["status"] = status
        body = b"".join(self.app(environ, start)).decode()
        return captured["status"], json.loads(body)

    def test_downloads_are_aggregated_by_country_not_identity(self):
        for _ in range(2):
            status, _ = self.call("/v1/download-complete", {"package_family": "institutional", "version": "0.3.0"})
            self.assertEqual(status, "201 Created")
        metrics = self.store.metrics()
        self.assertEqual(metrics["completed_downloads_total"], 2)
        self.assertEqual(metrics["downloads_by_day_country_package_version"][0]["country_code"], "UG")
        self.assertNotIn("ip_address", str(metrics).lower())
        self.assertNotIn("user_id", str(metrics).lower())

    def test_deployment_registry_stores_pseudonymous_deployment_id(self):
        status, _ = self.call("/v1/deployments/register",
            {"deployment_id": "KS-DEP-ABCDEF012345", "package_family": "institutional", "version": "0.3.0"})
        self.assertEqual(status, "201 Created")
        self.assertEqual(self.store.metrics()["registered_deployments_total"], 1)

    def test_invalid_gateway_token_rejected(self):
        status, _ = self.call("/v1/download-complete",
            {"package_family": "institutional", "version": "0.3.0"}, token="bad")
        self.assertEqual(status, "403 Forbidden")

    def test_admin_metrics_require_separate_token(self):
        status, _ = self.call("/admin/metrics", payload=None, token="bad")
        self.assertEqual(status, "403 Forbidden")


if __name__ == "__main__":
    unittest.main()
