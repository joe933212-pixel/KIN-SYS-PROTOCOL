# KIN-SYS privacy-preserving telemetry service

Copyright © 2026 Joel Kagoro.

This service is a separate server-side component. It is not part of the local-only Windows desktop process and must be deployed behind a trusted CDN or reverse proxy before it can collect real download geography.

## What it records

- Completed downloads, grouped by UTC day, two-letter country code, package family and version.
- Registered deployments, keyed by the random KIN-SYS Deployment ID and grouped by country, package family, version and status.
- First-seen and last-seen UTC day for each registered deployment.

It does **not** store names, email addresses, user IDs, client IP addresses, precise coordinates, device fingerprints, or institution names. The Deployment ID is pseudonymous, not anonymous: anyone who can access the registry can distinguish one deployment from another.

## Required deployment configuration

Set three separate secrets/configuration values and a release manifest:

- `KIN_SYS_TELEMETRY_INGEST_TOKEN`: at least 32 random characters; used only by the download gateway and deployment registration client.
- `KIN_SYS_TELEMETRY_ADMIN_TOKEN`: at least 32 random characters; used only by the operator dashboard/API.
- `KIN_SYS_TELEMETRY_GEO_HEADER`: trusted WSGI header name, default `HTTP_CF_IPCOUNTRY` for Cloudflare.
- `KIN_SYS_DOWNLOAD_MANIFEST`: JSON object mapping `package:version` to an HTTPS release asset URL, for example `{"institutional:0.3.0":"https://github.com/owner/repo/releases/download/v0.3.0/KIN-SYS-Setup-Windows-x64.exe"}`.

The reverse proxy must remove any client-supplied country header and set its own GeoIP country result. Never trust a country header from arbitrary direct internet clients. Restrict the service so only the trusted gateway can reach the ingest endpoints.

Run with a production WSGI server, TLS, persistent encrypted storage and network restrictions. The built-in Python development server is not a production deployment method.

## Endpoints

- `GET /download/{package_family}/{version}` — streams the configured release asset through the gateway and increments the aggregate only after the client consumes the complete response.
- `POST /v1/download-complete` — gateway-only event for a separately operated gateway that reports a completed transfer; JSON: `{"package_family":"institutional","version":"0.3.0"}`.
- `POST /v1/deployments/register` — gateway/client-only pseudonymous deployment registration; JSON: `{"deployment_id":"KS-DEP-...","package_family":"institutional","version":"0.3.0"}`.
- `GET /admin/metrics` — administrator-only aggregate report.

All ingest endpoints require `Authorization: Bearer <ingest-token>`; the metrics endpoint requires the separate admin token.

## Important measurement boundary

A download requested through `/download/{package_family}/{version}` is counted only after the gateway has fully streamed the configured asset to the client. A button click, HTTP request, or redirect is not counted. Direct GitHub Releases and GitHub Actions artifact URLs bypass this service. The public download links must point to the gateway before its counts represent all KIN-SYS downloads.

## Deployment registration boundary

The local onboarding module creates a Deployment ID and local credential, but does not silently transmit them to a remote service. A separately configured, disclosed registration client and explicit telemetry policy are still required before deployments appear in this central registry. Until that integration is enabled, local deployment records remain on the installing computer.

## Security and privacy

The service accepts only package family/version metadata and a Deployment ID. Country is derived from a trusted edge header. Raw IP addresses are neither read by the application nor written to its database. Configure web-server access logs to omit or anonymise client IP addresses if the stated no-IP retention policy is required end-to-end.
