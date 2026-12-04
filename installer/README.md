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
