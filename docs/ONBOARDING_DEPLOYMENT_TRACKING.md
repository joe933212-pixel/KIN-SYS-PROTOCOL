# KIN-SYS onboarding, deployment identity, and privacy-preserving distribution telemetry

Copyright © 2026 Joel Kagoro.

## Purpose

The installed application is the installer and operator entry point for a locally controlled KIN-SYS deployment. Installation is not complete onboarding. The first launch must guide the deploying party through institutional setup, MINAH registration/configuration, protocol configuration, validation, and activation.

This specification extends the existing installable Windows shell. It does not authorise changes to `main`, merge the installer PR, or publish a release.

## Local deployment key administration

The local workspace includes a key-rotation control. An administrator enters the currently active bootstrap bearer key; the local runtime verifies it, revokes it, issues a replacement 256-bit key, and returns the replacement once. The browser does not persist the key. The old key immediately stops authorising further rotation requests. This is a local reference credential lifecycle only; it is not a production public-key identity or remote registration mechanism.

## Current implementation status (PR #12)

The current Windows institutional reference package now contains a first-run wizard that persists and resumes local institution/deployment setup, records a declared MINAH owner/mandate/authority boundary, creates a unique Deployment ID, and issues a random 256-bit one-time bootstrap bearer key. Only the key digest and fingerprint are persisted; plaintext is shown once and is not stored by the onboarding module. Key rotation invalidates the prior key and retains its revocation record.

This is an initial local bootstrap credential, **not** the final asymmetric deployment key-pair design described below. It is not backed by TPM/HSM custody, does not prove possession to a central registry, and does not constitute production institutional authentication or legal authority.

A separate telemetry service and HTTPS download proxy now support completed-transfer counts by UTC day, country, package family and version, plus pseudonymous deployment registration and aggregate reporting. The service is not yet hosted, public downloads are not yet routed through it, and the desktop installer does not yet send remote deployment registrations. Therefore central download and deployment metrics are not yet live.

The wizard currently records declared institution and MINAH information in a local reference store. It does not yet call the existing authenticated institutional onboarding/MINAH domain services, because those require trusted institutional sessions, authority resolution and evidence verification. Live external MINAH connectivity, CEE/IVM deployment binding validation, protected asymmetric keys, central deployment registration/heartbeats, maintainer dashboard, and separate personal/enterprise/sovereign package outputs remain release gates.

The Windows installer in this PR is restricted to the institutional reference package family. Personal, enterprise and sovereign editions must be separate package builds; sovereign capabilities are not included here.

## Product flow

1. Install the package and initialise its local data directory.
2. Select the package family actually present in the installer. A package must not expose capabilities belonging to a higher-authority family.
3. Create the local deployment identity and key material.
4. Register the institution: legal/display name, institution identifier, jurisdiction, institutional category, deployment owner role, and evidence references.
5. Configure institutional authority: mandate reference/version, allowed operations, prohibited operations, decision boundaries, and approving authority.
6. Register/connect the institution's MINAH: agent kind/reference, owner, identity provider reference, mandate, permitted/prohibited operations, decision boundaries, version, and lifecycle status.
7. Configure the CEE/IVM runtime bindings and required policy/rule/source packages.
8. Run validation checks; show missing evidence and failed checks without silently activating.
9. Activate the local deployment only after required checks and authorised approval.
10. Provide an operator dashboard for deployment status, version, key rotation, suspension/revocation, and audit events.

The initial Windows package is a reference/demo package. It must clearly label synthetic adapters and must not represent a synthetic onboarding record as verified legal identity or production authority.

## Deployment identity keys

Each deployment receives a random, unique deployment identifier and a cryptographic key pair. The private key is generated on the deployment host and remains there, protected by the operating system's credential/key-protection facility. The tracking service receives only the public key. Private key material must never be uploaded, logged, displayed in diagnostics, or included in backups unless the institution explicitly controls that backup.

A deployment identity key is not:
- a person's login credential;
- an institution's legal identity;
- an authorisation to perform every protocol operation;
- a product licence or subscription entitlement.

Key lifecycle: generate, register public key, prove possession, rotate with an authenticated transition, revoke, and audit. Key rotation must retain the deployment identifier while recording key version and lifecycle events. A lost/revoked key must not be silently recreated as the same deployment.

## Download and deployment accounting

Keep these datasets distinct:

### Installer distribution events
Count requests and completed transfers separately. Record package family, version, release identifier, timestamp bucket, and country/region where a trusted delivery edge provides a coarse country code. A redirect/click must not be reported as a completed download.

GitHub release assets alone provide aggregate download counts and do not provide per-download geography. Geographic download reporting therefore requires a first-party download gateway or a CDN configured to supply a trusted country code. Do not claim location coverage when that signal is unavailable.

### Deployment registrations and lifecycle events
Record deployment ID, package family, installed version, declared deployment jurisdiction/country, key version/public-key fingerprint, registration/activation/suspension/revocation timestamps, and coarse operational status. Do not collect the institution's contact person, end-user identity, user names, email addresses, raw IP addresses, device fingerprints, precise GPS coordinates, or instruction/business payloads for product telemetry.

The deployment's declared jurisdiction is the authoritative location field for deployment reporting. Do not infer an institution's legal jurisdiction from its network address. Country inferred at the download edge is only an approximate download-origin metric and must be labelled as such.

### Privacy and security controls
- Publish a plain-language telemetry notice before enabling optional operational heartbeats.
- Make operational telemetry configurable; do not block local protocol execution if telemetry is unavailable.
- Keep security/audit records required to administer a deployment separate from product analytics.
- Minimise retention and publish the retention period.
- Restrict the registry dashboard to authorised KIN-SYS maintainers; log administrative access.
- Use TLS in transit, authenticated registration, rate limits, replay protection, and key rotation.
- Never persist raw client IP addresses. If country-level download reporting is enabled, derive country at a trusted edge and discard the source address before application logging/storage.
- Never send institution names or user identities to product analytics unless a separate, explicit legal/operational requirement is approved.

## Package-family isolation

Personal, enterprise, institutional, and sovereign packages are separate build profiles. Higher-tier capabilities must be excluded from lower-tier packages at build/package time, not merely hidden behind a UI toggle. Sovereign deployment functions require a separately authorised build and deployment process. The current Windows reference installer must not claim sovereign readiness.

## Required tracking dashboard

The maintainer view should show:
- installer download requests and completed transfers by release/package/version;
- coarse download-origin country counts, including an explicit Unknown bucket;
- registered and active deployments by package/version and declared jurisdiction;
- first activation, last successful heartbeat (if enabled), suspended and revoked counts;
- key version and rotation/revocation audit events;
- exportable aggregate reports.

It must not show people, personal device identifiers, raw IP addresses, or instruction contents.

## Implementation and release gates

Do not advertise this as complete until:
- the first-launch onboarding wizard persists and resumes each step safely;
- the wizard calls the existing institutional onboarding and MINAH deployment domain services rather than duplicating their rules;
- institutional sessions and approval authority are real and fail closed; local demo mode is unmistakably synthetic;
- key generation, protected storage, proof-of-possession, rotation, revocation, and recovery have automated tests;
- the distribution gateway distinguishes completed downloads from requests and reports geography only when the trusted edge provides it;
- telemetry opt-out, outage behaviour, retention, deletion, and no-raw-IP guarantees are tested;
- package-family build outputs are inspected to confirm sovereign capabilities are absent from lower-tier packages;
- installer installation, first launch, onboarding, restart/resume, upgrade, uninstall/data-retention, and smoke tests pass on Windows.

No production deployment, telemetry collection, or remote tracking endpoint is enabled by this specification alone.


## Trusted institutional-domain integration seam (next build increment)

The desktop runtime now has a dedicated `TrustedInstitutionalOnboardingBridge` adapter in `protocol-reference/institutional_onboarding_bridge.py`. It is designed to submit institution, jurisdiction, MINAH deployment, and runtime-binding records through the existing `InstitutionalOnboardingAdministration` facade.

The bridge does not create identity or authority. A deployment host must inject:
- a trusted session-context provider that returns the tenant and actor assertion from the authenticated institutional session;
- an evidence-reference provider that returns references resolvable by the configured trusted evidence verifier; and
- the existing institutional onboarding administration service, backed by the institutional registry and authority resolver.

The browser/local onboarding form cannot supply tenant IDs, actor assertions, or evidence-verification results. The bridge rejects session context embedded in submitted domain records and fails closed when trusted providers are absent. The local installer currently does not ship a production institutional session provider or evidence connector, so this seam is testable but not yet a live institutional identity integration. A local onboarding record remains a declaration, not a verified institution or authorised MINAH.

This is an integration boundary, not a claim of production readiness. The next work is to implement institution-selected OIDC login and trusted grant/evidence adapters, then wire those adapters into the packaged runtime without placing client secrets or private keys in the desktop UI or telemetry service.
