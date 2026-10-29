# Interline security review — 29 October 2026

## Summary

Better Auth email/password login and local ALTCHA proof-of-work checks are implemented. Anyone can register and create a room. Admission, session ownership, origin checks, request limits, room cleanup, and caption sender checks are enforced on the server or authenticated media boundary. This is a focused review and regression test, not proof that the application has no vulnerabilities.

## High priority findings addressed

1. **Unauthenticated resource allocation and bearer-only room access.** Creating rooms could reserve the scarce inference slots without an account. `backend/app.py:96` now requires a Better Auth session and a fresh room-purpose bot challenge. `backend/accounts.py:25` binds room session capabilities to the signed-in account on join, refresh, leave, removal and diagnostic routes. Invalid/missing login is denied; authentication outages fail closed. Unit tests cover anonymous allocation, cross-account stolen capabilities and auth outages.

2. **Stale rooms occupied capacity after people left.** `backend/lifecycle.py:29` reconciles with LiveKit presence. Empty rooms expire after a 120-second grace period; a failed presence request is not treated as absence. `backend/security.py:44` supplies LiveKit's required room-create grant for deletion, and participant administration is room-scoped. Ending or removing a participant ends the 1:1 room. Old invites cannot be reused. Reconciliation also removes unauthorized participants.

3. **Bots could automate registration, login and room creation.** `auth/server.mjs:28` enables persistent Better Auth limits, plus proxy-address and account admission limits. `auth/bot.mjs:31` atomically consumes signed, purpose-bound, expiring proofs before verification. Stored challenge parameters prevent client-controlled work-factor abuse. Challenges are capped at 2,000 pending entries. Replay, purpose substitution, expiry and concurrent consumption are tested. Proof-of-work increases automation cost; it does not establish that a caller is human.

## Medium priority findings addressed

4. **Request and telemetry resource exhaustion.** `backend/http_limits.py:7` bounds JSON bodies to 64 KiB, including chunked requests, and validates origins and hosts. Caddy caps authentication requests at 16 KiB. Metrics have batch, context, per-session frequency and export limits. `backend/metrics.py:70` retains at most 20,000 events per room and removes telemetry older than seven days during writes. CSV formula-like values are escaped. The API is internal on LAN Docker; the production host-network configuration binds it to loopback.

5. **Browser defense in depth.** `frontend/src/main.js:145` accepts captions only from authenticated worker identities and validates room, recipient, language, freshness and sequence. Human tokens cannot publish data. `deploy/Caddyfile.lan:41` adds CSP and frame blocking. Rendered names/transcripts are escaped or assigned with textContent. The worker is visible to the SDK so sender validation works, but excluded from the two-person UI.

6. **Account cookie and CSRF protection.** `auth/server.mjs:23` uses Better Auth password hashing, a 12-character minimum, a persistent randomly generated server secret, one-day sessions and no session cookie cache. HTTPS uses Secure, HttpOnly, SameSite=Lax cookies. Auth writes require the exact configured origin. The public proxy overwrites the client-address header; its value is trusted only because auth/API ports are not published. Server session lookup uses a separate internal key-protected endpoint to avoid consuming visitors' login rate limits.

## Residual risks and demo limits

7. **Open admission can still consume two genuine call slots.** Accounts and proof-of-work do not eliminate deliberate abuse or distributed denial of service. Public registration remains enabled as requested. An Internet-facing event needs upstream traffic controls and operational monitoring; changing backend language does not solve this.

8. **Email ownership, recovery and additional providers are not configured.** The local demo supports email/password registration, sign-in and sign-out. It does not claim verified email ownership, send recovery emails, or present nonfunctional Google/GitHub buttons. SMTP or OAuth credentials and a suitable public callback domain are needed to add those flows.

9. **Self-hosted media token revocation has a window.** New participant JWTs expire after 60 seconds, but LiveKit can refresh connected sessions. Server room deletion and five-second reconciliation mitigate unauthorized reconnects; they are not instantaneous cryptographic revocation. New conversations always use a fresh room ID.

10. **Scope of verification.** Python security/admission suite: 48 tests passed. Auth suite: real Better Auth signup/sign-in/logout, cookie flags, cross-origin rejection and bot misuse checks passed. Frontend production build passed. npm audit reported zero known vulnerabilities for the resolved frontend and auth dependencies at review time. This does not cover unpublished vulnerabilities, every Python/OS package, volumetric DoS, or a third-party penetration test. Speech/latency results are separate from security checks.

## Sources

- [Better Auth SQLite support](https://better-auth.com/docs/adapters/sqlite)
- [Better Auth rate limits and trusted proxy boundary](https://better-auth.com/docs/concepts/rate-limit)
- [ALTCHA server verification](https://altcha.org/docs/integration/server/)
- [LiveKit room-service permissions](https://docs.livekit.io/reference/other/roomservice-api/)
- [LiveKit token grants and revocation limits](https://docs.livekit.io/frontends/reference/tokens-grants/)

Review workflow: local `security-best-practices` skill. User authorization included implementation of the fixes.
