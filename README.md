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

For a three-minute judging walkthrough, start with **Report an issue → Try a sample grievance**. The samples create editable drafts through the same intake API used for new complaints. The citizen must review and confirm each one. Use a fresh demo database for each rehearsal, especially if an earlier pothole case remains open.

| Approximate timing | What to show |
| --- | --- |
| 0:00–1:30 | File **Routine pothole report** and copy its grievance reference. Show the automatic assignment, supervisor GPS photos, and citizen acceptance that closes the routine case. |
| 1:30–2:10 | File **Exposed live wire**. Open the Decision Passport and show the recorded policy reasons for human review. |
| 2:10–3:00 | File **Related pothole report** from the **Second citizen** workspace while a matching pothole report is still open. Show the shared incident with two distinct grievance references. In **Platform admin → Workflow traces**, inspect the relevant routing or incident trace. |

For the duplicate segment, start a second routine sample and keep it open before filing the related sample. The **Workflow traces** view shows the model, confidence, policy category, and historical case IDs when those fields were recorded. It follows the administrator’s case access and omits narratives and precise GPS coordinates. Copy a correlation ID from the view to find the corresponding external trace when Langfuse is configured.

### Complete application walkthrough

1. **Open the homepage.** Select **Report an issue** to enter the citizen workspace, or select a department shortcut to start with its categories. Use separate browser profiles or windows with isolated sessions for the other roles.
2. **Prepare and confirm.** Choose English, Hindi, or Marathi, describe the issue and its impact, and select the state, district, taluk or subdistrict, and hobli if listed. Select **Review details**. Answer the follow-up questions, review the proposed category and priority, and re-review after edits. Take an optional GPS photo, check the confirmation box, and submit.
3. **Follow the case.** Keep the `GRV-…` reference. Use **My grievances**, the homepage **Track a grievance** control, or a notification. The case page shows the next action, current owner, deadlines, and Decision Passport. An unmatched route or a sensitive report waits for an authorized officer to approve the route.
4. **Carry out the field work.** In one of the four regional rollout departments, the system assigns an active worker and supervisor in the receiving division. The assigned supervisor saves a GPS before photo, the worker starts and posts progress or submits completion, and the supervisor saves a GPS after photo and verifies the work. If the assigned team becomes ineligible, the worker process dispatches a replacement when one is configured. A replacement starts a new cycle and the earlier photos stay on the case.
5. **Accept, reject, or appeal.** The citizen reviews the recorded work. Acceptance closes an eligible routine case. If a case requires human closure, the officer records that decision after acceptance. Rejection with a reason starts corrective work on the same reference. An appeal is available after a resolution response, and **Report lack of action** is available for open cases.
6. **Handle escalations.** Use **My higher reviews** in the staff queue. The assigned reviewer acknowledges the review and records a finding, revised target, corrective action, or onward referral. In the four regional departments, the escalation path is department head → Deputy Commissioner → state authority → organization authority. The worker checks missed deadlines and can advance unresolved reviews automatically. For a local rehearsal, **Department directory → Run demo accountability check** runs an immediate assessment and simulated notification delivery.
7. **Manage and audit.** Platform admins use **Staff membership** to configure eligible workers and their supervisors, **Regional coverage** for routing, and **Escalation policy** for future reports. **Workflow traces** and the case’s **Decision Passport** show system decisions and recorded actions. Check the case’s accountability section for escalation and notification delivery status.

The **Tracking receipt** shows the first queue, current department, and reference. For a file awaiting approval, sign in as the receiving regional officer or platform admin, open **Routing review**, and click the reference. In a staff queue, pasting a complete `GRV-…` reference offers **Open by reference**. The demo case’s **Switch demo workspace** control keeps that reference through sign-in. For older reports filed against the original Nanded location list, choose **Legacy demo division** in the staff area picker and select the department. A worker can open the file once the case is assigned to them.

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
- Run the FastAPI container as one service and `python -m backend.accountability` as a separate worker. Keep secure cookies enabled. For Vercel, set the project root to `frontend` and set `CIVIC_API_ORIGIN` in the Preview and Production environments before building. Use the deployed API's HTTPS origin, for example `https://api.example.org`. Before promoting a preview, check that `/api/health` and `/api/config` respond on its Vercel URL. The browser uses same-origin routes. Set request body and rate limits at the API gateway.
- Configure `CIVIC_AI_URL` as an OpenAI-compatible API base URL and set the corresponding model IDs. The text path uses multilingual category concepts and authorized review when the provider is unavailable. Voice recording and audio upload require a configured transcription model. For dense retrieval, run `python -m backend.index_history` after importing the corpus.
- Set the Langfuse URL and credentials on a dedicated synthetic demo instance to export allowlisted OTLP spans. Search Langfuse with the correlation ID shown in the Decision Passport. A public trace URL and a hosted demo require an authorized deployment.
- The in-app notification is persisted at the time of the case action. The worker records a separate simulated delivery outcome. To exercise the HTTP receiver, set a shared `CIVIC_WEBHOOK_SECRET` and point `CIVIC_MOCK_WEBHOOK_URL` at the dedicated `/api/webhooks/mock` route. Organizer contact placeholders are never used as destinations.

### Manual Vercel deployment from GitHub

Use the [API environment template](.env.vercel.api.example) for `civicsetu-ai-api` and the [web environment template](.env.vercel.web.example) for `civicsetu-ai`. Replace the placeholders in the Vercel dashboard and save the database URL and storage key as secrets. For a local copy, use `.env.vercel.api.local` and `.env.vercel.web.local`, which Git ignores.

1. Prepare a dedicated hosted database and configure sign-in and private evidence storage as described above. Apply the migrations and import the department catalog and geography from a local terminal pointed at that hosted database.
2. For a new API deployment, connect this GitHub repository to `civicsetu-ai-api`. Use `main`, the repository root, and the **FastAPI** framework preset. Set the backend environment variables in this project. The repository's `app.py` is the entrypoint. Deploy and open `/api/health` on the API's production URL. Use an existing hosted CivicSetu API if one is already available.
3. Connect the same repository to `civicsetu-ai`. Use `main`, the `frontend` root directory, and the **Next.js** framework preset. Set `CIVIC_API_ORIGIN` to the HTTPS origin of the deployed API. Use the URL without `/api` at the end. Deploy the frontend.
4. Open `/api/health` on the frontend URL to check the connection, then sign in and file a test grievance. Verify that it appears in the receiving queue. Run `python -m backend.accountability` on a persistent worker service pointed at the same hosted database for scheduled deadline checks.

## Verification

```powershell
./.venv/Scripts/python.exe -m pytest -q
./.venv/Scripts/python.exe -m alembic check
npm.cmd --prefix frontend run check
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend exec -- playwright install chromium
npm.cmd --prefix frontend test
```

To use installed Microsoft Edge for Playwright, set `CIVIC_PW_CHANNEL=msedge`. The browser suite starts isolated API and web servers on ports 8109 and 3109 and creates a fresh fixture database and evidence directory per run. To start an existing test build, first build with `CIVIC_API_ORIGIN=http://127.0.0.1:8109` and `CIVIC_NEXT_OUTPUT_DIRECTORY=.next-playwright`, then set `CIVIC_PW_PREBUILT=1` for the browser run. The optional PostgreSQL test needs `CIVIC_TEST_POSTGRES_URL` for an empty disposable cluster with pgvector. It creates test roles and a small substitute for the Supabase Auth and Storage schemas.

The local demo exposes the [interactive API reference](http://127.0.0.1:3000/api/docs).

See the [development roadmap](DEVELOPMENT_ROADMAP.md) for the verified scope and limitations, [architecture](ARCHITECTURE.md) for state and service boundaries, and [security guidance](SECURITY.md) for privacy and hosted configuration.
