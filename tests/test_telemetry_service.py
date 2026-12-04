import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from email.message import Message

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

    def test_gateway_counts_only_a_fully_consumed_download(self):
        class FakeAsset(io.BytesIO):
            def __init__(self):
                super().__init__(b"installer-bytes")
                self.headers = Message()
                self.headers["Content-Type"] = "application/octet-stream"
                self.headers["Content-Length"] = "15"
            def close(self):
                super().close()
        fake = FakeAsset()
        app = TelemetryApplication(self.store, "i" * 40, "a" * 40,
                                   download_manifest={"institutional:0.3.0": "https://downloads.example/installer.exe"})
        environ = {"REQUEST_METHOD": "GET", "PATH_INFO": "/download/institutional/0.3.0",
                   "HTTP_CF_IPCOUNTRY": "KE"}
        captured = {}
        def start(status, headers): captured["status"] = status
        with patch("telemetry_service.urlopen", return_value=fake):
            stream = app(environ, start)
            self.assertEqual(captured["status"], "200 OK")
            self.assertEqual(b"".join(stream), b"installer-bytes")
        self.assertEqual(self.store.metrics()["completed_downloads_total"], 1)
        self.assertEqual(self.store.metrics()["downloads_by_day_country_package_version"][0]["country_code"], "KE")

    def test_aborted_download_is_not_counted(self):
        class FakeAsset(io.BytesIO):
            def __init__(self):
                super().__init__(b"large-installer")
                self.headers = Message()
                self.headers["Content-Type"] = "application/octet-stream"
                self.headers["Content-Length"] = "15"
        app = TelemetryApplication(self.store, "i" * 40, "a" * 40,
                                   download_manifest={"institutional:0.3.0": "https://downloads.example/installer.exe"})
        environ = {"REQUEST_METHOD": "GET", "PATH_INFO": "/download/institutional/0.3.0",
                   "HTTP_CF_IPCOUNTRY": "KE"}
        def start(status, headers): pass
        with patch("telemetry_service.urlopen", return_value=FakeAsset()):
            stream = app(environ, start)
            next(stream)
            stream.close()
        self.assertEqual(self.store.metrics()["completed_downloads_total"], 0)

    def test_invalid_gateway_token_rejected(self):
        status, _ = self.call("/v1/download-complete",
            {"package_family": "institutional", "version": "0.3.0"}, token="bad")
        self.assertEqual(status, "403 Forbidden")

    def test_admin_metrics_require_separate_token(self):
        status, _ = self.call("/admin/metrics", payload=None, token="bad")
        self.assertEqual(status, "403 Forbidden")


if __name__ == "__main__":
    unittest.main()
