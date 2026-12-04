# Copyright © 2026 Joel Kagoro. Licensed under Apache-2.0; see LICENSE and NOTICE.
import unittest
from unittest.mock import Mock

from institutional_onboarding_administration import InstitutionalOnboardingAdministration
from institutional_onboarding_bridge import (
    InstitutionalBridgeRejected,
    InstitutionalBridgeUnavailable,
    TrustedInstitutionalOnboardingBridge,
)


class TrustedInstitutionalBridgeTests(unittest.TestCase):
    def setUp(self):
        registry = Mock()
        for method in ("create_record_with_event", "get_current_record",
                       "list_records", "list_events"):
            setattr(registry, method, Mock())
        authority = Mock()
        authority.resolve = Mock()
        evidence_verifier = Mock()
        evidence_verifier.verify = Mock()
        self.administration = InstitutionalOnboardingAdministration(
            registry, authority, evidence_verifier
        )
        self.administration.register = Mock(return_value={
            "resource_type": "institution", "resource_id": "BANK-UG-01",
            "version": "1.0", "status": "PENDING_VERIFICATION",
            "created": True,
        })
        self.context = {
            "tenant_id": "tenant-ug-01",
            "actor_assertion": {"claims": {"signed": "host supplied"}},
        }
        self.evidence_calls = []

        def evidence_provider(**kwargs):
            self.evidence_calls.append(kwargs)
            return "evidence:registry-document-01"

        self.bridge = TrustedInstitutionalOnboardingBridge(
            self.administration,
            session_context_provider=lambda: dict(self.context),
            evidence_reference_provider=evidence_provider,
        )

    def test_registration_uses_host_session_and_trusted_evidence(self):
        record = {
            "institution_id": "BANK-UG-01",
            "legal_name": "Example Bank",
            "jurisdiction_ref": "UG",
            "status": "PENDING_VERIFICATION",
            "verification_ref": None,
        }
        result = self.bridge.register(
            resource_type="institution", version="1.0",
            event_id="evt-register-01", record=record,
        )
        self.assertTrue(result["created"])
        kwargs = self.administration.register.call_args.kwargs
        self.assertEqual(kwargs["tenant_id"], "tenant-ug-01")
        self.assertEqual(kwargs["actor_assertion"], self.context["actor_assertion"])
        self.assertEqual(kwargs["evidence_ref"], "evidence:registry-document-01")
        self.assertEqual(self.evidence_calls, [{
            "resource_type": "institution",
            "resource_id": "BANK-UG-01",
            "version": "1.0",
        }])

    def test_browser_record_cannot_override_tenant_or_actor_context(self):
        record = {
            "institution_id": "BANK-UG-01",
            "legal_name": "Example Bank",
            "jurisdiction_ref": "UG",
            "status": "PENDING_VERIFICATION",
            "verification_ref": None,
            "tenant_id": "attacker-tenant",
            "actor_assertion": {"forged": True},
        }
        with self.assertRaises(InstitutionalBridgeRejected):
            self.bridge.register(
                resource_type="institution", version="1.0",
                event_id="evt-forged-01", record=record,
            )
        self.administration.register.assert_not_called()

    def test_missing_trusted_providers_fail_closed(self):
        bridge = TrustedInstitutionalOnboardingBridge(
            self.administration,
            session_context_provider=None,
            evidence_reference_provider=None,
        )
        self.assertEqual(bridge.status()["status"], "NOT_CONFIGURED")
        with self.assertRaises(InstitutionalBridgeUnavailable):
            bridge.register(
                resource_type="institution", version="1.0",
                event_id="evt-unavailable-01",
                record={"institution_id": "BANK-UG-01"},
            )

    def test_missing_verified_session_does_not_register(self):
        bridge = TrustedInstitutionalOnboardingBridge(
            self.administration,
            session_context_provider=lambda: {"tenant_id": "", "actor_assertion": {}},
            evidence_reference_provider=lambda **_: "evidence:ref",
        )
        with self.assertRaises(InstitutionalBridgeRejected):
            bridge.register(
                resource_type="institution", version="1.0",
                event_id="evt-no-session-01",
                record={"institution_id": "BANK-UG-01"},
            )
        self.administration.register.assert_not_called()


if __name__ == "__main__":
    unittest.main()
