# KIN-SYS Windows installer

Copyright © 2026 Joel Kagoro. Licensed under Apache-2.0; see repository LICENSE and NOTICE.

The installer is a per-user Windows x64 desktop application. It bundles the existing isolated CPython portable runtime and the local KIN-SYS reference service, plus a native WinForms/WebView2 shell. It does not require a Python installation or a remote KIN-SYS server.

## User experience

1. Download `KIN-SYS-Setup-Windows-x64.exe` and its `.sha256` checksum from the GitHub Release.
2. Run the installer; it installs under the current user's LocalAppData, so administrator privileges are not required.
3. The installer provisions the Microsoft WebView2 Evergreen runtime.
4. Launch KIN-SYS Protocol from the Start Menu or optional desktop shortcut.
5. The desktop window starts the local service, waits for its health endpoint, and displays the local dashboard.
6. Close the desktop window to stop the service. The local demo database remains under `%LOCALAPPDATA%\KIN-SYS\data`.

## Current scope

This first installable milestone packages the existing synthetic reference sandbox. It is not an institution-ready production deployment: identity and authority are synthetic, MINAH is deterministic/mock, external effects are disabled, and the service is loopback-only. Do not use real personal, confidential, or financial data.

The installer is unsigned until the project obtains and configures a code-signing certificate. CI produces a SHA-256 checksum; users should verify it before running the installer.


## Deployment identity and telemetry

The local onboarding record stores a Deployment ID, deployment profile, declared jurisdiction, MINAH configuration, key fingerprint and a digest of the active bootstrap key. Key rotation revokes the previous credential and preserves its revocation record. The bootstrap credential is a local reference bearer key, not an asymmetric signing key; it is not a production key-custody solution.

The separate `services/telemetry_service.py` component aggregates completed downloads by UTC day, country, package family and version, and registered deployments by pseudonymous Deployment ID. It does not store user identities or IP addresses. It is not automatically hosted or connected to GitHub downloads in this build. A trusted download gateway/CDN and an explicit deployment-registration client must be configured before central metrics are populated.

This Windows installer is the institutional reference package. Personal and enterprise editions must be built as separate packages with their own capability sets. Sovereign capabilities are not included; they require a separate authorised package and deployment controls.
