# Security

The API is the mutation boundary. Roles come from server-managed memberships. Customer-supplied identifiers and extracted text carry no authority. Protected categories and their evidence require explicit per-case authorization. Sensitive closure requires an authorized, recorded human decision after citizen acceptance.

Keep production secrets in environment variables. Configure HTTPS and secure cookies in hosted environments. Use a dedicated instance for simulated accounts and sanitized data. Send security reports privately to the repository owner with affected routes, roles and expected behavior.

## Boundaries

- Sessions use opaque, revocable tokens stored as digests. Mutations require a same-origin request header. A login quota applies in-process. Protect hosted API routes with gateway-level limits before a public rollout.
- Direct database roles receive no write grants. PostgreSQL RLS scopes the available case-status and notification projections. Full records are served by FastAPI through explicit ownership, organization, department, division and assignment checks. Keep the database connection and privileged storage key server-side.
- The identity link is stored separately. Staff case views with identity hiding omit the original narrative, free-text facts, evidence, and note contents. Current workers may submit written completion evidence for those cases. Citizens retain access to their own case content.
- Geography lookups expose public place names and parent relationships. Case queues still require active memberships and apply department and division scope before region filtering. Protected staff views omit the hobli and exclude those cases from hobli-specific filters.
- Photo submissions require a camera session scoped to the actor, draft or case, evidence kind and revision. The server validates JPEG contents and structured location fields, strips embedded metadata and consumes the capture session atomically with the evidence write. Exact coordinates remain private in the database. The web application reads photos through authenticated, case-scoped routes backed by a private bucket in hosted mode. Hardware-level camera and GPS authenticity remains outside the browser's guarantees.
- Mock webhooks authenticate raw payloads with HMAC. Receipt IDs make replay idempotent. The sender records retry and terminal failure outcomes. No external provider receives organizer contact details.
- The observability exporter runs only in demo mode and uses an allowlist of event names, status, models, confidence and historical identifiers. Raw citizen narratives, photographs, precise locations, identities and credentials remain outside the trace payload.
