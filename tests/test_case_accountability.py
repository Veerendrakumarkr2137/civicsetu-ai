from datetime import datetime, timedelta

from backend.accountability import assess
from test_workflow import action, assign_work, client, complete_road, confirm, draft_request, instance, submit_road


def stamp(value):
    return datetime.fromisoformat(value).replace(tzinfo=None)


def test_priority_and_scoped_department_transfer(instance):
    citizen, officer, worker, admin, receiving = (
        client(instance, role) for role in ("citizen", "officer", "worker", "admin", "other_officer")
    )
    draft = draft_request(citizen, "A streetlight is not working near the Market Junction.", impact="community",
                          location="Nanded", category="DEMO-C009", answers={"anchor": "Market Junction"})
    assert draft["fields"]["priority"] == 1
    record = submit_road(citizen)
    path = f"/api/cases/{record['id']}"
    initial = citizen.get(path).json()
    assert initial["priority"] == 1 and initial["responsible_officer"] == "Division officer"
    assert citizen.post(f"{path}/priority", json={"priority": 3, "note": "A reason for the change."}).status_code == 403
    assert officer.post(f"{path}/priority", json={"priority": 2, "note": "Field team confirmed a passable lane."}).json()["priority"] == 2
    assert action(officer, record, "assign", worker=worker.get("/api/me").json()["id"]).status_code == 200
    assert officer.get(path).json()["acknowledged_at"]
    notices = officer.get("/api/notifications").json()
    notice_id = next(item["id"] for item in notices if item["reference"] == record["reference"])
    assert citizen.post(f"/api/notifications/{notice_id}/read").status_code == 404

    body = {"category": "DEMO-C009", "note": "Inspection identified an electricity asset as the responsible service."}
    assert officer.post(f"{path}/transfer", json=body).status_code == 403
    choices = admin.get(f"{path}/routing-officers", params={"category": "DEMO-C009", "transfer": "true"})
    assert choices.json()[0]["id"] == receiving.get("/api/me").json()["id"]
    result = admin.post(f"{path}/transfer", json=body)
    assert result.status_code == 200, result.text
    moved = result.json()
    assert moved["reference"] == record["reference"] and moved["deadline"] == initial["original_deadline"]
    assert moved["acknowledged_at"] is None and moved["work_order"]["status"] == "UNASSIGNED"
    assert {event["action"] for event in moved["timeline"]} >= {"DEPARTMENT_TRANSFERRED", "WORK_ASSIGNMENT_WITHDRAWN"}
    assert officer.get(path).status_code == 404 and worker.get(path).status_code == 404
    old_notice = next(item for item in officer.get("/api/notifications").json() if item["id"] == notice_id)
    assert old_notice["reference"] is None
    assert any(item["reference"] == record["reference"] for item in receiving.get("/api/notifications").json())
    assert action(receiving, record, "acknowledge").json()["acknowledged_at"]
    assert citizen.get(f"{path}/evidence/{initial['evidence'][0]['id']}").status_code == 200


def test_missed_work_reaches_next_authority_and_preserves_target(instance):
    citizen, officer, supervisor, admin = (
        client(instance, role) for role in ("citizen", "officer", "supervisor", "admin")
    )
    record = submit_road(citizen)
    path = f"/api/cases/{record['id']}"
    before = citizen.get(path).json()
    missed = stamp(before["acknowledgement_due"]) + timedelta(minutes=1)
    assess(instance.state.sessions, missed)
    assess(instance.state.sessions, missed)
    reviews = supervisor.get(path).json()["reviews"]
    assert len(reviews) == 1 and reviews[0]["kind"] == "MISSED_ACKNOWLEDGEMENT" and reviews[0]["can_act"]
    assert [row["id"] for row in supervisor.get("/api/cases?pending_review=true").json()] == [record["id"]]
    review = f"{path}/higher-review/{reviews[0]['id']}"
    assert officer.post(review, json={"action": "acknowledge"}).status_code == 403
    acknowledged = supervisor.post(review, json={"action": "acknowledge"})
    assert acknowledged.json()["reviews"][0]["status"] == "ACKNOWLEDGED"
    assess(instance.state.sessions, stamp(reviews[0]["due"]) + timedelta(minutes=1))
    assert supervisor.post(review, json={"action": "acknowledge"}).status_code == 403
    assert admin.get(path).json()["reviews"][0]["can_act"]
    revised = admin.post(review, json={"action": "set_target", "hours": 72, "finding": "inaction_confirmed",
                                      "note": "The office missed the response. The backup crew will inspect the road."})
    assert revised.status_code == 200, revised.text
    view = citizen.get(path).json()
    assert view["deadline"] != view["original_deadline"] == before["original_deadline"]
    assert view["reviews"][0]["status"] == "DECIDED" and view["reviews"][0]["finding"] == "inaction_confirmed"
    assert admin.post(review, json={"action": "acknowledge"}).status_code == 409


def test_appeal_reopens_same_grievance_and_keeps_gps_evidence(instance):
    citizen, officer, worker, supervisor = (
        client(instance, role) for role in ("citizen", "officer", "worker", "supervisor")
    )
    record = submit_road(citizen)
    assign_work(officer, worker, record)
    complete_road(worker, record)
    closed = action(citizen, record, "accept").json()
    assert closed["status"] == "CLOSED"
    path = f"/api/cases/{record['reference']}"
    body = {"kind": "APPEAL", "reason": "The road edge still poses a risk after the reported repair."}
    assert client(instance, "neighbor").post(f"{path}/higher-review", json=body).status_code == 404
    appeal = citizen.post(f"{path}/higher-review", json=body)
    assert appeal.status_code == 200, appeal.text
    reviews = citizen.post(f"{path}/higher-review", json=body).json()["reviews"]
    assert len(reviews) == 1 and reviews[0]["kind"] == "APPEAL"
    decision = supervisor.post(f"{path}/higher-review/{reviews[0]['id']}",
                               json={"action": "corrective", "note": "Inspect the damaged edge and repair the full segment."})
    assert decision.status_code == 200, decision.text
    corrected = citizen.get(path).json()
    assert corrected["status"] == "CORRECTIVE_ACTION" and corrected["work_order"]["cycle"] == 1
    assert corrected["reference"] == record["reference"] and corrected["evidence"] == closed["evidence"]
    assign_work(officer, worker, record)
    assert action(worker, record, "complete", note="Inspected the road again.").status_code == 422


def test_immediate_danger_remains_in_authorized_routing_review(instance):
    citizen, officer, admin = (client(instance, role) for role in ("citizen", "officer", "admin"))
    draft = draft_request(citizen, impact="immediate", location="Nanded",
                          answers={"anchor": "Market Junction", "segment": "Left lane"})
    assert draft["fields"]["urgent"] and draft["fields"]["priority"] == 0
    submitted = confirm(citizen, draft).json()
    assert submitted["status"] == "HUMAN_REVIEW_REQUIRED" and submitted["identity_hidden"]
    assert action(officer, submitted, "assign").status_code == 404
    received = citizen.get(f"/api/cases/{submitted['id']}").json()
    assert received["first_route"]["queue"] == "Routing review"
    assert received["first_route"]["department"] == "Demo Roads"
    legacy = admin.post("/api/auth/demo/legacy/DEMO-D002/officer")
    assert legacy.status_code == 200 and legacy.json()["division"] == "DEMO-D002-DIV"
    assert admin.get("/api/catalog").json()["can_filter_region"] is False
    assert admin.get(f"/api/cases/{submitted['id']}").status_code == 404
    assert admin.post("/api/auth/demo/admin").status_code == 200
    reviewed = admin.post(f"/api/cases/{submitted['id']}/review",
                          json={"category": "DEMO-C001", "note": "Verified the road authority and safety report."})
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["status"] == "ASSIGNED"
    assert reviewed.json()["first_route"] == received["first_route"]
