from datetime import datetime, timedelta
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.accountability import assess
from backend.catalog import DEMO_ORG
from backend.geography import SNAPSHOT, import_snapshot, seed_demo_regions
from backend.models import Profile
from test_geography import regional_account, regional_draft
from test_workflow import HEADERS, action, capture_payload, client, confirm, instance, photo


@pytest.fixture
def filed_grievance(instance):
    with instance.state.sessions.begin() as db:
        import_snapshot(db, SNAPSHOT)
        citizen = db.scalar(select(Profile).where(Profile.email == "citizen@civicsetu.test"))
        seed_demo_regions(db, DEMO_ORG, citizen.password_hash)
    citizen = client(instance, "citizen")
    draft = regional_draft(citizen, "H-KA-200102").json()
    result = confirm(citizen, draft)
    assert result.status_code == 200, result.text
    return instance, citizen, result.json()


def authority(app, region, role):
    session = TestClient(app, headers=HEADERS)
    response = session.post(f"/api/auth/demo/oversight/{region}/{role}")
    assert response.status_code == 200, response.text
    return session


def capture_site(supervisor, path, kind):
    url = f"{path}/evidence/{kind}"
    gps = capture_payload(supervisor, url)
    response = supervisor.post(url, files={"photo": photo()}, data={"capture": json.dumps(gps)})
    assert response.status_code == 200, response.text


def test_automatic_assignment_and_supervisor_gps_inspection(filed_grievance):
    app, citizen, record = filed_grievance
    supervisor = regional_account(app, "S-29", "DEMO-D001", "supervisor")
    worker = regional_account(app, "S-29", "DEMO-D001", "worker")
    other = regional_account(app, "S-29", "DEMO-D002", "supervisor")
    path = f"/api/cases/{record['reference']}"
    details = citizen.get(path).json()
    assert details["supervised"] and details["work_order"]["supervisor_name"] == "Karnataka supervisor"
    assert details["work_order"]["worker"] == worker.get("/api/me").json()["id"]
    assert other.get(path).status_code == 404
    assert worker.post(f"{path}/evidence/SITE_BEFORE/capture").status_code == 403
    assert action(worker, record, "start").status_code == 422
    capture_site(supervisor, path, "SITE_BEFORE")
    assert action(worker, record, "start").json()["status"] == "IN_PROGRESS"
    assert action(worker, record, "complete", note="The damaged road section was resurfaced.").json()["status"] == "AWAITING_SUPERVISOR_VERIFICATION"
    assert action(citizen, record, "accept").status_code == 409
    assert action(supervisor, record, "verify_work", note="I checked the lane.").status_code == 422
    capture_site(supervisor, path, "SITE_AFTER")
    response = action(supervisor, record, "verify_work", note="I inspected and verified the completed field work.")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "AWAITING_CITIZEN_VERIFICATION"
    assert {(item["kind"], item["cycle"]) for item in response.json()["evidence"]} == {("SITE_BEFORE", 0), ("SITE_AFTER", 0)}
    rejected = action(citizen, record, "reject", note="The road edge remains damaged.").json()
    assert rejected["work_order"]["cycle"] == 1 and rejected["work_order"]["status"] == "ASSIGNED"
    assert len(rejected["evidence"]) == 2
    assert action(worker, record, "start").status_code == 422


def test_department_referral_escalates_through_dc_and_state(filed_grievance):
    app, citizen, record = filed_grievance
    head = regional_account(app, "S-29", "DEMO-D001", "department_head")
    state = authority(app, "S-29", "state_authority")
    other_state = authority(app, "S-27", "state_authority")
    dc = authority(app, "D-525", "district_authority")
    other_district = authority(app, "D-526", "district_authority")
    path = f"/api/cases/{record['reference']}"
    assert state.get(path).status_code == dc.get(path).status_code == 200
    assert other_state.get(path).status_code == other_district.get(path).status_code == 404
    assert state.get("/api/metrics").json()["total"] == 1 and other_state.get("/api/metrics").json()["total"] == 0
    assert len(state.get("/api/cases?limit=1&offset=1").json()) == 0

    referred = state.post(f"{path}/department-referral", json={"reason": "Check the pending road repair and coordinate the field team."})
    assert referred.status_code == 200, referred.text
    review_id = referred.json()["reviews"][0]["id"]
    review_url = f"{path}/higher-review/{review_id}"
    assert dc.post(review_url, json={"action": "acknowledge"}).status_code == 403
    reply = head.post(review_url, json={"action": "record_decision", "note": "The crew has been contacted. Work remains outstanding."})
    assert reply.status_code == 200, reply.text
    first = reply.json()["reviews"][0]
    assert first["level"] == 3 and first["status"] == "ACKNOWLEDGED"
    assess(app.state.sessions, datetime.fromisoformat(first["due"]).replace(tzinfo=None) + timedelta(seconds=1))
    moved = next(item for item in dc.get(path).json()["reviews"] if item["id"] == review_id)
    assert moved["authority_name"] == "Deputy Commissioner" and moved["can_act"]
    assert head.post(review_url, json={"action": "acknowledge"}).status_code == 403
    response = dc.post(review_url, json={"action": "escalate", "note": "State intervention is required for the pending repair."})
    assert response.status_code == 200, response.text
    review = next(item for item in state.get(path).json()["reviews"] if item["id"] == review_id)
    assert review["authority_name"] == "State authority" and review["can_act"]
    assert citizen.get(path).json()["reference"] == record["reference"]
