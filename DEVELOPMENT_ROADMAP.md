# Development roadmap

| Phase | Implemented | Main files | Verification |
| --- | --- | --- | --- |
| 1. Foundation | Project context, database schema, sessions, memberships, directory and CSV imports | `backend/catalog.py`, `backend/auth.py`, `backend/models.py`, foundation migration | Applied SQLite migration and imported 20 departments, 30 categories and 800 organizer records. |
| 2. Lifecycle | Draft confirmation, verified routing, officer assignment, completion, citizen decisions and corrective work | `backend/main.py`, `backend/cases.py`, `tests/test_workflow.py` | Ran API lifecycle tests with separate accounts and full browser closure with persisted evidence. |
| 3. Intelligence | LangGraph classification, multilingual clarification, historical retrieval and separate incident membership | `backend/intake.py`, `backend/intelligence.py`, `backend/index_history.py` | Exercised English, Hindi and Marathi text, cross-language retrieval, grouping, unrelated-case refusal and independent decisions. |
| 4. Accountability | Historical delay baseline, scheduler, repeated dispute review, configurable escalation and delivery receipts | `backend/accountability.py`, admin API | Exercised pre-breach risk, overdue levels, repeated rejection and retry/idempotency paths with controlled clocks. |
| 5. Workspaces | Role-specific queues, authenticated evidence, decisions, live updates, workload and admin settings | `frontend/app/`, `backend/evidence.py` | Verified citizen, officer and worker browser journeys and mobile layout. |
| 6. Reliability | Append-only audit records, identity protection, safe provider failure path, OTLP export and PostgreSQL guards | Guard migration, `backend/observability.py`, `tests/` | Exercised SQLite permissions and audit immutability, provider failure, and the trace export contract. Ran the migrations on local PostgreSQL with pgvector and checked direct read scopes across owners, departments and tenants. |
| 7. Demo setup | Locked installs, local runner, Docker Compose configuration, organizer seed workflow and hosted setup instructions | `README.md`, `backend/demo_server.py`, Dockerfiles and Compose | Built Next.js for production and ran Playwright against the built app. Compose configuration validates. |

## Acceptance coverage

| Acceptance area | Observed scope |
| --- | --- |
| Multilingual text, location questions, confirmation and routing | Verified in API tests. Browser tests confirmed that missing details link to their fields, editing clears consent, and the reviewed water-supply report submits successfully. |
| Voice and editable transcript | API integration tested with an injected provider response and failure. Live transcription needs a configured speech provider. |
| Department and tenant boundaries, protected identity and sensitive closure | Verified local API isolation, PostgreSQL RLS with test roles, and the explicit human closure branch. |
| RAG, duplicate and recurring incidents | Verified real stored historical references, cross-language concept ranking, and a pgvector query with a test vector. Live dense embeddings require a configured provider. Tests exercise independent citizen outcomes, an unrelated match, reversible incident grouping and recurrence. |
| SLA prediction, reminders, escalations and repeat disputes | Verified with historical records and controlled timestamps. The risk score is a statistical heuristic for the demonstration. |
| Evidence, acceptance, rejection and corrective orders | Verified across the API and browser using generated test photographs. |
| Live status, notifications and signed mock webhooks | Observed cross-session status update in the browser. Verified signature rejection, idempotent receipts and retryable delivery in API tests. |
| Audit and live observability | Verified local AI_SYSTEM events, correlation IDs, immutability, and sanitized Langfuse payload shape. A live Langfuse dashboard needs dedicated credentials. |

The hosted Supabase Auth and Storage endpoints, a live transcription and embedding provider, and a public observability dashboard need environment credentials and a deployment authorization. The demo uses the worker's simulated delivery channel and organizer-supplied synthetic data.

The local API suite passed 10 tests. The PostgreSQL and pgvector test passed separately on a disposable cluster. The 18-request authenticated read smoke test through Next.js used four concurrent readers and recorded 46 ms median and 99 ms maximum latency on the development machine.

## Regional directory and department sections

The regional migration added 36 states and union territories, 790 districts, 7,112 subdistricts, and 857 Karnataka hoblis from the documented snapshots. Existing case references and assignments stayed intact. Department sections now use scoped queues, and administrators can configure regional routing, create divisions, and scope supervisor accounts. A directory with no subdistrict rows accepts district-level reporting.

The API suite passed 12 tests, including the directory completeness assertions, department and state isolation, inherited routes, explicit coverage blocks, and preservation of existing assignments. The PostgreSQL migration and protected projection tests passed on a disposable cluster. Both production-build Playwright tests passed, including the full Karnataka hobli-to-closure journey and mobile department scope. A separate live browser check confirmed the location picker, Public Works department section, and admin coverage lookup in the running port 3001 preview.

## Camera evidence and grievance workflow plan

Before, after and dispute photographs now use a live camera and fresh browser location. Authenticated capture sessions expire after 10 minutes and can be used once. Completion for a photo-required category requires a GPS photo from the assigned worker in the active cycle. The [grievance workflow plan](GRIEVANCE_WORKFLOW_PLAN.md) maps six public portals and specifies priorities, service milestones, escalation ownership and independent review for the next phases.

The API suite passed 13 tests. The disposable PostgreSQL test passed separately and verified access restrictions for photo capture sessions and exact coordinates. Alembic reported no pending schema changes. A copied SQLite fixture retained its two grievance references and four existing evidence records after migration. The frontend type check and both production-build Playwright tests passed. The browser journey used a simulated camera and location to verify the low-accuracy rejection, capture, persistence and closure path. Physical phone capture remains a pilot check.

## Priority, service ownership and higher review

The application now records impact and priority, office acknowledgements, progress deadlines and the original service target. Administrators can transfer early cases to an eligible receiving officer. Scoped supervisors and organization administrators have action queues for missed milestones and citizen requests. A reviewer can record a finding, revise a target or order corrective work without replacing earlier case references, citizen decisions or camera evidence. Service policies configure time limits and completion proof for future grievances.

The API suite passed 17 tests covering protected routing, transfers, missed deadlines, reviewer independence and reopened work cycles. The disposable PostgreSQL access test passed and the SQLite and PostgreSQL migrations matched the models. Both production browser tests passed, including the Karnataka hobli workflow through GPS completion, citizen appeal and supervisor-ordered corrective work. The local demo and its monitoring worker were started and the workspace returned HTTP 200.

## Four-department field and authority workflow

Water Supply, Sanitation, Public Health and Roads were selected by case volume in the organizer's synthetic history. New ordinary regional cases automatically dispatch to an active supervisor and worker in the receiving division. The supervisor captures the GPS before photo, reviews the worker's completion report, captures the after photo and verifies the work before the citizen's decision. Unresolved oversight reviews route from the department head through the district's Deputy Commissioner, state authority and organization admin. Active, scoped memberships control viewing and decisions.

Nineteen local API tests, one disposable PostgreSQL test and three production browser tests passed. The tests covered automatic dispatch, blocked starts without a before photo, both supervisor captures, citizen rejection and reassignment, state and district access boundaries, and an unresolved referral advancing through the Deputy Commissioner to state oversight. The migration and model checks passed on SQLite and PostgreSQL.

## Homepage and workspace navigation

Citizens can start a report from one of the four demo departments or look up a grievance by reference after sign-in. Workspace links restore the selected page or grievance after a reload. Notification links are available while the recipient has access to the case. Staff select their role before choosing the state, district or department required for that role.

Nineteen API tests and one disposable PostgreSQL test passed. Checks covered department transfers and notification access. Alembic reported no model changes on SQLite and PostgreSQL, and the frontend type check and Compose validation passed. The running demo passed Edge smoke checks at 320, 390, 760 and 1440 pixels. A separate local check used the demo credentials to exercise the email sign-in path for a tracked grievance.

All four production-build browser tests passed. They covered department shortcuts, invalid and out-of-scope references, browser history, notification read state, authority access, the confirmation checkbox, automatic field assignment, simulated GPS before-and-after evidence, citizen closure, and a corrective ruling by the department head.
