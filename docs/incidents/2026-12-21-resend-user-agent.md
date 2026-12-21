# Incident: transactional email rejection (2026-12-21)

Status: remediation proposed; production recovery not verified.

## Evidence
Production revision securecode-00146-xur returned HTTP 503 on registration. Operator Cloud Shell tests using the configured sender and secret returned HTTP 200 with curl, HTTP 403 with Python-urllib/3.12 (Cloudflare error 1010), and HTTP 200 with SecureCode/1.0. This isolates the reproduced client identification failure; production image provenance and delivery remain unverified.

## Specification
Identify the HTTPS client as SecureCode/1.0; preserve authorization, idempotency, timeout, payload, verification policy and exception contract. Log only fixed event names and numeric HTTP status; never log credentials, recipient, payload, tokens or provider response body.

## Verification and release gates
Run adapter regression tests, existing authentication tests and full CI. Confirm deployed image provenance and logging formatter preserves safe event/status fields. Deploy candidate with no production traffic; check health/readiness and authorized real email flow. Promote only after successful checks. Preserve prior revision for rollback. Recover pending account through normal resend and confirmation; do not manually activate or delete accounts. Record actual CI run, revision, delivery and login evidence before closing incident.
