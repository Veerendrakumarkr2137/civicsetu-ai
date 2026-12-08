# CivicSetu AI

Every Voice Heard. Every Action Tracked. Every Resolution Verified.

A grievance redressal and accountability platform for HackFusion 4. Citizens submit and verify reports. Scoped staff review, assign, document, and escalate work. The workspace labels every simulated department and synthetic dataset.

## Run locally

Install Python 3.14 and Node.js 22. From the repository root in PowerShell:

```powershell
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements.lock
npm.cmd --prefix frontend ci

# Optional. Fetch the HackFusion organizer's synthetic pack before the first run.
./.venv/Scripts/python.exe -m backend.catalog fetch

# Terminal 1. Migrate, import the data, create demo accounts, and start the API.
./.venv/Scripts/python.exe -m backend.demo_server

# Terminal 2. Start the web workspace.
npm.cmd --prefix frontend run dev

# Terminal 3. Run SLA monitoring, mock delivery, and any configured trace export.
$env:CIVIC_DEMO = "1"
./.venv/Scripts/python.exe -m backend.accountability
```

Open [CivicSetu on localhost](http://localhost:3000). On macOS or Linux use `.venv/bin/python`, `npm`, and `export CIVIC_DEMO=1`. On first startup, the demo server uses the organizer CSVs under `.data/official` when present and falls back to the labeled `fixtures/` pack. After downloading the organizer pack, point `CIVIC_DATABASE_URL` at a fresh database path in both Python terminals to start a separate demo with the organizer data.

If port 3000 is busy, run `npm --prefix frontend run dev -- --hostname 127.0.0.1 --port 3001` and open [the alternate local preview](http://127.0.0.1:3001).

For containerized development, run `docker compose up --build`. The web app binds to localhost and the API and worker share a named data volume.

## Demonstration

Use private windows or separate browser profiles to keep citizen and staff sessions open simultaneously. All accounts below are simulated.

1. **Routine report.** File a pothole report as the citizen, select a region and confirm. CivicSetu assigns an eligible supervisor and worker in Public Works. Open the same state's **Supervisor** workspace and save the GPS before photo. In the **Field worker** workspace, start the job and submit it for inspection. The supervisor saves a GPS after photo and verifies the work. The citizen checks the evidence and accepts or disputes the result.
2. **Protected report.** Describe an exposed live wire. Choose an electricity staff workspace for the report's state. The case requires authorized human review. The officer sees the route and the limited location details. After review, the worker completes the order with written evidence. Citizen acceptance leaves the case Accepted until an authorized officer records closure.
3. **Shared incident.** File matching reports as Citizen and Second citizen using the same taluka, landmark, road segment, and meaning. Staff can inspect match factors and undo grouping. Each citizen keeps their own reference and decision.
4. **Corrective work.** Reject completion with a reason. CivicSetu opens a new work cycle with a new proof requirement and dispatches an eligible team for the four regional departments. The earlier evidence and decisions remain available.
5. **Escalation.** Use **State authority** to see cases across that state and refer an unresolved case to the **Department head**. A missed review deadline advances an unresolved referral to the district's **Deputy Commissioner**, then to state oversight and the organization authority. The assigned reviewer can also forward it directly with a reason.

The state workspace picker provides simulated field, department and oversight accounts. Department heads are available for Water Supply, Sanitation, Public Health and Roads. The named quick accounts serve the earlier Nanded demo queues. Credentials for those legacy accounts and remaining departments use the same `CivicSetu-demo-42` password in the local demonstration.

Photo evidence requires camera and precise-location permissions in a secure browser context. Use localhost on the development computer or HTTPS on a phone. Each capture needs location accuracy within 100 metres and must be submitted within 10 minutes. A GPS completion photo is required where the service policy calls for it. The [grievance workflow plan](GRIEVANCE_WORKFLOW_PLAN.md) maps government portal features to CivicSetu's prioritization, escalation and review phases.

## Geography and department management

- **Citizen and staff.** Open **Department sections** to browse relevant service categories and scoped queues. Use **Filter by region** to narrow case totals and lists. New reports retain the chosen state, district, subdistrict and any available Karnataka hobli. [Geography snapshot and provenance](datasets/README.md)
- **Administrators.** Open **Department directory → Regional coverage** to inspect current coverage, create divisions and save routing rules. More specific district, subdistrict and hobli rules take precedence. Disabling the effective rule sends new reports to routing review. Use **Staff membership** to link a field worker to an eligible supervisor and scope department heads, Deputy Commissioners, and state authorities to their jurisdictions.
- **Data updates.** Use `python -m backend.geography <csv>` after migrations to load a validated geography snapshot. The local demo initializes the included data and simulated state dispatch divisions on startup. Hosted environments use independently authorized routing and staff assignments. The importer preserves existing geographic IDs and requires a reviewed migration when an existing ID changes parents.

## Hosted configuration

Use the environment keys listed in [the environment example](.env.example). Export them in the shell or configure them through the hosting platform. The Python settings module reads the process environment.

- Set `CIVIC_DATABASE_URL` to a dedicated PostgreSQL SQLAlchemy URL using `postgresql+psycopg://`. Run `python -m alembic upgrade head` as the database migration owner. The hosted migration installs RLS, creates a private evidence bucket when Supabase Storage is present, and enables pgvector when the extension is available.
- Configure the Supabase URL, publishable Auth key and server-only Storage credential. Provision users in Supabase Auth. A successful sign-in creates their CivicSetu profile. Import an organization with `python -m backend.catalog import --org <id> --name "<name>"`, then use `python -m backend.provision <id> <email>` for its first administrator. Use `--sensitive` only for a designated protected-case reviewer. The admin workspace configures staff scopes and escalation timing.
- Run the FastAPI container as one service and `python -m backend.accountability` as a separate worker. Keep secure cookies enabled. For Vercel, set the project root to `frontend` and make its build-time `CIVIC_API_ORIGIN` the API's HTTPS origin. The browser uses same-origin routes. Set request body and rate limits at the API gateway.
- Configure `CIVIC_AI_URL` as an OpenAI-compatible API base URL and set the corresponding model IDs. The text path uses multilingual category concepts and authorized review when the provider is unavailable. Voice recording and audio upload require a configured transcription model. For dense retrieval, run `python -m backend.index_history` after importing the corpus.
- Set the Langfuse URL and credentials on a dedicated synthetic demo instance to export allowlisted OTLP spans. Search Langfuse with the correlation ID shown in the Decision Passport. A public trace URL and a hosted demo require an authorized deployment.
- The in-app notification is persisted at the time of the case action. The worker records a separate simulated delivery outcome. To exercise the HTTP receiver, set a shared `CIVIC_WEBHOOK_SECRET` and point `CIVIC_MOCK_WEBHOOK_URL` at the dedicated `/api/webhooks/mock` route. Organizer contact placeholders are never used as destinations.

## Verification

```powershell
./.venv/Scripts/python.exe -m pytest -q
./.venv/Scripts/python.exe -m alembic check
npm.cmd --prefix frontend run check
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend exec -- playwright install chromium
npm.cmd --prefix frontend test
```

To use installed Microsoft Edge for Playwright, set `CIVIC_PW_CHANNEL=msedge`. The browser suite starts isolated API and web servers on ports 8109 and 3109. The optional PostgreSQL test needs `CIVIC_TEST_POSTGRES_URL` for an empty disposable cluster with pgvector. It creates test roles and a small substitute for the Supabase Auth and Storage schemas.

The local demo exposes the [interactive API reference](http://127.0.0.1:3000/api/docs).

See the [development roadmap](DEVELOPMENT_ROADMAP.md) for the verified scope and limitations, [architecture](ARCHITECTURE.md) for state and service boundaries, and [security guidance](SECURITY.md) for privacy and hosted configuration.
