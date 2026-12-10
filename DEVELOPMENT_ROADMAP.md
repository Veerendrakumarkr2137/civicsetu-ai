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

## Workspace recovery and tablet layout

The live-update check now retries workspace data after an outage even when the server revision stays the same. A successful load clears the matching directory, draft, or catalog error. Notifications have separate loading and empty states. The homepage photo fits its grid column at tablet widths. Camera capture checks the current GPS timestamp before generating a preview, using the same freshness window as the API.

Nineteen local API tests passed. Alembic reported no pending SQLite model changes, and Compose validation passed. The running Edge preview showed four department shortcuts and recovered from a simulated API outage with an unchanged revision. The homepage fit at widths of 320, 390, 760, 761, 768, 800 and 1440 pixels without horizontal overflow.

## GPS photo stamp

New in-app camera photographs include a GPS panel beneath the original frame. It shows the reported area, an offline coordinate grid, the capture time in IST, and device accuracy. The local preview displays precise coordinates. Saved case photos use an approximate grid while the exact coordinates continue through the existing private evidence metadata.

The production build, all five Edge browser tests, and 19 local API tests passed. The browser journey confirmed that the stamp appears on a simulated capture and stays in the saved JPEG after reload. The local demo and its API returned HTTP 200.

## HackFusion judging rehearsal

Demo intake now offers editable starter drafts for a routine pothole, an exposed live wire, and a related pothole. The same intake and confirmation API handles sample and newly written cases. The routing audit records specific review conditions. Administrators can inspect scoped, structured system traces and use their correlation IDs to find the corresponding Langfuse records when export is configured.

The clean organizer import loaded 20 departments, 30 categories, and 800 historical reports. Separate organizer-data checks exercised field assignment, duplicate grouping with independent references, protected-case scope, and the review gate. Nineteen API tests, one disposable PostgreSQL test, and all six production-build browser tests passed. Type checking, SQLite and PostgreSQL model checks, and Compose validation passed. The organizer-data preview ran on port 3002, and Edge played the 137-second captioned walkthrough captured from the browser tests.

The local rehearsal uses synthetic cases and simulated camera and GPS input. A public observability dashboard and live speech or dense-embedding providers require configured service credentials. The private GitHub repository requires judges to have access to the submitted revision.

## Full application walkthrough

The homepage describes filing, tracking, verification and higher review. Case pages identify the next participant and step and display escalation delivery results. If a regional field team becomes ineligible, the accountability worker dispatches an eligible replacement when available and preserves the original grievance reference, service target and evidence. Only actual citizen rejections count toward repeated-dispute alerts. Administrator creation of a new worker membership now completes supervisor validation before inserting the membership.

Twenty API tests and eight production-build browser tests passed. The browser runs covered routine GPS completion and appeal, protected-case closure after the officer’s decision, and referral through the department head, Deputy Commissioner, state and organization authority to corrective work. The API replacement test verified the waiting state, two successive reassignments, retained evidence and a new GPS before-photo requirement. SQLite migration validation and Compose configuration checks passed.

## Case tracking and staff routing access

The homepage links to the full department catalog alongside the four featured services. Each case shows a tracking receipt with its first queue, receiving department and reference. Admins and scoped officers can find files awaiting approval in Routing review, open them directly by reference, or carry the reference through a demo workspace switch. The staff picker also supports the older demo divisions. Admins can assign eligible field workers for cases that use manual assignment.

Twenty API tests, all nine production-build browser tests, the frontend type check, SQLite model validation and Compose configuration checks passed. A separate live check opened an existing Karnataka Water Supply case in the admin and regional officer workspaces and an older Public Health case in its legacy officer workspace. The original local demo’s routing queue retained all four existing files.

## Routing decisions and field handoffs

Routing review explains missing notes, unavailable coverage and missing receiving staff. Selecting the same category preserves its receiving-officer check. In the simulation, switching from a grievance keeps its reference and prefills the suggested staff role, state and department. Legacy queues explain their assignment scope and only show the region filter when the division uses regional routing.

Twenty SQLite API tests, the disposable PostgreSQL access and migration test, and all ten production-build Edge tests passed. The browser checks included all six admin views at mobile width, coverage lookup recovery, protected routing and closure, and escalation through district and state oversight. On fresh organizer data, one grievance in each of Roads, Water Supply, Sanitation and Public Health reached the assigned supervisor and worker and closed after simulated GPS evidence, supervisor inspection and citizen acceptance. The original local demo retained its four grievance references.

## Fresh synthetic rehearsal database

A clean organizer database was migrated and populated through authenticated grievance actions. Seven simulated cases demonstrate routing review, field assignment, supervisor inspection, citizen verification, routine and protected closure, and corrective work after escalation from the department head to organization authority. The prior local databases were archived, and both previews now use the new database.

All ten production-build Edge tests and twenty SQLite API tests passed. The active database and both archives passed SQLite integrity checks. A live Edge check verified the seven case references, tracking and GPS evidence after reload, and the Sanitation supervisor’s next action. The accountability worker assessed the open synthetic cases and recorded simulated notification delivery.

## Public homepage and workspace redesign

The public homepage has direct reporting and tracking actions, four featured department cards, a guide to the grievance workflow, expandable help, and staff access. The navy and saffron theme extends to the citizen, department, and authority workspaces. Motion follows the browser’s reduced-motion preference. The homepage uses an illustrative field inspection image.

The live Edge preview passed layout checks at 320, 390, 760, 761, 768, 1024, and 1440 pixels. The checks covered keyboard access to the help section, reduced motion, all six admin views, and tracking a closed case with its GPS evidence. The production build, frontend type check, SQLite migration check, twenty SQLite API tests, and all ten production-build Edge tests passed.

## Vercel release preparation

The Vercel frontend and FastAPI projects have been created and linked. The frontend verifies the HTTPS API origin during Vercel preview and production builds. The local checks covered the Vercel build, the resulting API rewrite, twenty SQLite API tests, SQLite migration validation, and a dedicated PostgreSQL migration and access test. The live deployment requires a hosted CivicSetu API or approval to provision its dedicated PostgreSQL database and private evidence storage.

## Public demo sign-in

The hosted homepage links to a browser walkthrough with citizen, officer, supervisor and field worker demo roles. The walkthrough uses a fictional pothole case and simulated before and after evidence. Progress is stored in the browser tab and the walkthrough makes no requests to the grievance API.

The production-build browser test exercised role selection, reload recovery, every handoff, citizen closure and reset. TypeScript, twenty SQLite API tests and SQLite migration validation passed.
