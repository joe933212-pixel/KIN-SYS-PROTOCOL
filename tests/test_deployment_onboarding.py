import tempfile
import unittest
from pathlib import Path

from deployment_onboarding import DeploymentOnboarding


class DeploymentOnboardingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.service = DeploymentOnboarding(root / "deployment.sqlite3")

    def tearDown(self):
        self.temp.cleanup()

    def institution(self, profile="institutional"):
        return self.service.save_institution({
            "profile": profile, "institution_name": "Example Institution",
            "country_code": "UG", "sector": "Financial services",
            "institution_reference": "ORG-REF-01",
        })

    def minah(self):
        return self.service.register_minah({
            "minah_name": "Institution MINAH", "minah_mode": "institution_managed",
            "minah_authority": "Assess and route eligible instructions",
            "minah_owner_role": "Head of Digital Operations",
            "boundaries": ["May assess instructions", "Must not move funds"],
        })

    def test_first_run_requires_institution_then_minah_then_activation(self):
        self.assertEqual(self.service.status()["step"], "institution")
        self.institution()
        self.assertEqual(self.service.status()["step"], "minah")
        self.minah()
        self.assertEqual(self.service.status()["status"], "READY")
        result = self.service.activate()
        self.assertTrue(result["onboarded"])
        self.assertTrue(result["deployment_id"].startswith("KS-DEP-"))
        self.assertTrue(result["one_time_key"])
        self.assertTrue(self.service.verify_key(result["one_time_key"]))
        self.assertNotIn("one_time_key", self.service.status())

    def test_sovereign_profile_is_not_available_in_windows_package(self):
        with self.assertRaisesRegex(ValueError, "separate authorised package"):
            self.institution("sovereign")

    def test_other_package_families_are_not_enabled_in_institutional_installer(self):
        for profile in ("personal", "enterprise"):
            with self.subTest(profile=profile):
                with self.assertRaisesRegex(ValueError, "institutional reference package"):
                    self.institution(profile)

    def test_cannot_register_minah_before_institution(self):
        with self.assertRaisesRegex(ValueError, "institution registration"):
            self.minah()

    def test_cannot_activate_before_minah_is_registered(self):
        self.institution()
        with self.assertRaisesRegex(ValueError, "Complete institution and MINAH"):
            self.service.activate()

    def test_key_rotation_invalidates_previous_key(self):
        self.institution()
        self.minah()
        first = self.service.activate()["one_time_key"]
        second = self.service.rotate_key()["one_time_key"]
        self.assertNotEqual(first, second)
        self.assertFalse(self.service.verify_key(first))
        self.assertTrue(self.service.verify_key(second))


if __name__ == "__main__":
    unittest.main()
