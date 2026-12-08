# Architecture

Next.js serves the role-based workspace and proxies same-origin API requests to FastAPI. FastAPI validates sessions, loads staff memberships and executes transactional domain services through SQLAlchemy. Alembic owns schema versions. SQLite and authenticated local evidence delivery provide a credential-free development mode. The hosted target is Supabase PostgreSQL, Auth and private Storage.

The intake workflow proposes a category and asks for missing fields. A server-side policy gate validates category, jurisdiction, sensitivity and assignment before case creation. The grievance, work order, timeline, audit and notification records are persisted together. Citizen verification is independent for every grievance in a shared incident.

Trusted configuration consists of imported categories, jurisdictions, departments and memberships. Model suggestions, free text and files cross the boundary as bounded data. Case state and escalation state are separate.

## Intake and agent actions

The LangGraph flow runs classification and the policy gate. Draft fields, version, owner and confirmed case reference persist in SQL. The user can resume a draft after closing the browser. Confirmation snapshots category flags, service policy and SLA. Independent database transactions handle review, worker progress, evidence metadata, feedback, and work orders. A case version and database uniqueness constraints guard against concurrent transitions and duplicate cycles.

The organizer directory maps sample talukas to departments. The importer models one simulated district division per department and a subdivision for each listed taluka. The source department and category IDs are kept unchanged for the organizer demo organization. Unknown or conflicting routes remain in human review. Platform staff can onboard an organization through the import CLI and verify active memberships in the admin workspace.

Regional reports use a separate geography hierarchy with immutable parent paths and official source codes. Jurisdiction is resolved against an authorized department's most specific active regional rule. An explicit inactive rule blocks inheritance at that area. The demo provisions one division per state and department. Division-scoped supervisors use the same regional boundary in the API and PostgreSQL RLS. Existing cases keep their legacy location and assignment.

## Historical retrieval and shared incidents

The offline path ranks historical records using multilingual concept and lexical vectors. Configured PostgreSQL deployments can index dense provider embeddings and query pgvector. Result rows include the historical ID, score, taluka and recorded resolution.

Incident matching first narrows candidates to compatible organization, category, department, taluka and recent records. It then checks report times, normalized landmarks or asset IDs, road-segment conflicts and semantic score. A high-confidence active match links a grievance to the incident. A matching closed case can instead establish recurrence. Human reviewers can unlink or reattach cases within their scope. Every report has an independent work order, evidence trail and verification decision.

## Accountability and observability

The worker estimates remaining work from the 75th percentile of historical resolution time, current stage, open department workload and recurrence. Alerts compare estimated work to time remaining. Category-specific policies configure reminders, escalation levels and repeat-dispute thresholds. SLA events carry recipient and delivery state, with a unique grievance and trigger pair to make repeated runs safe.

The frontend receives authenticated server-sent events with a short revision-check fallback. Supabase deployments can also publish the owned notification projection. Private photographs pass through authenticated case-scoped routes. The in-app camera requests a fresh browser location with each capture. The server binds a short-lived, single-use session to the user, target, proof type and draft version or work cycle, and consumes it in the evidence transaction. JPEG images are decoded, size-limited, normalized and stripped of embedded metadata. Capture time, coordinates and accuracy are stored as private structured fields. The SQL audit trail is append-only. A credentialed worker can export sanitized demo-only OTLP spans using the same correlation IDs used in the Decision Passport.
