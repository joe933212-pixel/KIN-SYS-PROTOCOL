# Copyright © 2026 Joel Kagoro. Licensed under Apache-2.0; see LICENSE and NOTICE.
"""Trusted-session bridge from the local installer to institutional domain onboarding.

This adapter deliberately does not authenticate an administrator, mint an actor
assertion, or verify evidence. Those responsibilities remain with institution-
controlled providers injected by the deployment host. Without those providers,
domain registration is unavailable and local declarations remain unverified.
"""
from __future__ import annotations

from typing import Any, Callable

from institutional_onboarding_administration import (
    InstitutionalOnboardingAdministration,
    InstitutionalOnboardingError,
)

_RESOURCE_IDS = {
    "institution": "institution_id",
    "jurisdiction": "package_id",
    "minah": "deployment_id",
    "binding": "binding_id",
}


class InstitutionalBridgeUnavailable(RuntimeError):
    """The trusted institutional integration has not been configured."""


class InstitutionalBridgeRejected(ValueError):
    """The trusted session or evidence context is incomplete or rejected."""


class TrustedInstitutionalOnboardingBridge:
    """Submit domain records using only host-injected verified context.

    session_context_provider must return tenant_id and actor_assertion from an
    authenticated institutional session. evidence_reference_provider must
    return a reference that the administration service's trusted verifier can
    resolve. Neither value is accepted from the desktop browser or local form.
    """

    def __init__(
        self,
        administration: InstitutionalOnboardingAdministration | None,
        *,
        session_context_provider: Callable[[], dict[str, Any]] | None,
        evidence_reference_provider: Callable[..., str] | None,
    ):
        self._administration = administration
        self._session_context_provider = session_context_provider
        self._evidence_reference_provider = evidence_reference_provider

    @property
    def configured(self) -> bool:
        return (
            isinstance(self._administration, InstitutionalOnboardingAdministration)
            and callable(self._session_context_provider)
            and callable(self._evidence_reference_provider)
        )

    def status(self) -> dict[str, Any]:
        return {
            "configured": self.configured,
            "status": "READY" if self.configured else "NOT_CONFIGURED",
            "authority_source": "institutional_session" if self.configured else None,
            "evidence_source": "trusted_evidence_verifier" if self.configured else None,
            "local_declarations_are_verified": False,
        }

    def register(
        self,
        *,
        resource_type: str,
        version: str,
        event_id: str,
        record: dict[str, Any],
    ) -> dict[str, Any]:
        if not self.configured:
            raise InstitutionalBridgeUnavailable(
                "TRUSTED_INSTITUTIONAL_INTEGRATION_NOT_CONFIGURED"
            )
        if resource_type not in _RESOURCE_IDS:
            raise InstitutionalBridgeRejected("UNSUPPORTED_RESOURCE_TYPE")
        if not isinstance(record, dict):
            raise InstitutionalBridgeRejected("DOMAIN_RECORD_MUST_BE_OBJECT")
        if {"tenant_id", "actor_assertion", "actor_claims", "session"} & set(record):
            raise InstitutionalBridgeRejected("SESSION_CONTEXT_MUST_NOT_COME_FROM_DOMAIN_RECORD")
        resource_id = record.get(_RESOURCE_IDS[resource_type])
        if not isinstance(resource_id, str) or not resource_id.strip():
            raise InstitutionalBridgeRejected("DOMAIN_RESOURCE_ID_REQUIRED")

        # The tenant and actor assertion are obtained from the trusted host
        # session. The browser cannot supply or override either value.
        try:
            context = self._session_context_provider()
        except Exception as exc:
            raise InstitutionalBridgeRejected("INSTITUTIONAL_SESSION_UNAVAILABLE") from exc
        if not isinstance(context, dict):
            raise InstitutionalBridgeRejected("INSTITUTIONAL_SESSION_CONTEXT_INVALID")
        tenant_id = context.get("tenant_id")
        actor_assertion = context.get("actor_assertion")
        if not isinstance(tenant_id, str) or not tenant_id.strip():
            raise InstitutionalBridgeRejected("INSTITUTIONAL_TENANT_CONTEXT_REQUIRED")
        if not isinstance(actor_assertion, dict):
            raise InstitutionalBridgeRejected("VERIFIED_ACTOR_ASSERTION_REQUIRED")

        try:
            evidence_ref = self._evidence_reference_provider(
                resource_type=resource_type,
                resource_id=resource_id,
                version=version,
            )
        except Exception as exc:
            raise InstitutionalBridgeRejected("REGISTRATION_EVIDENCE_UNAVAILABLE") from exc
        if not isinstance(evidence_ref, str) or not evidence_ref.strip():
            raise InstitutionalBridgeRejected("REGISTRATION_EVIDENCE_REQUIRED")

        try:
            return self._administration.register(
                tenant_id=tenant_id,
                resource_type=resource_type,
                version=version,
                event_id=event_id,
                record=record,
                actor_assertion=actor_assertion,
                evidence_ref=evidence_ref,
            )
        except InstitutionalOnboardingError:
            # Preserve stable domain error codes, not resolver internals.
            raise
