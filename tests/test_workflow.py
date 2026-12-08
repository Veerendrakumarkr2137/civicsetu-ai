from io import BytesIO
import json
from pathlib import Path
from time import time

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import func, select

from backend.catalog import DEMO_ORG, FILES, FIXTURE, demo_accounts, load_pack
from backend.config import Settings
from backend.main import create_app
from backend.models import Audit, Evidence, Grievance, Incident, WorkOrder


HEADERS = {"X-CivicSetu-Request": "1"}
PHOTO = ("road.jpg", b"", "image/jpeg")


@pytest.fixture
def instance(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'civic.db').as_posix()}"
    monkeypatch.setenv("CIVIC_DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    settings = Settings(database=url, evidence_dir=tmp_path / "evidence", demo=True, secure_cookie=False)
    app = create_app(settings)
    app.state.test_settings = settings
    with app.state.sessions.begin() as db:
        files = {name: Path("fixtures", name).read_text(encoding="utf-8") for name in FILES}
        assert load_pack(db, files, DEMO_ORG, "Test district", FIXTURE)["categories"] == 8
        demo_accounts(db, "test-demo-password")
    return app


def client(app, account):
    result = TestClient(app, headers=HEADERS)
    response = result.post(f"/api/auth/demo/{account}")
    assert response.status_code == 200, response.text
    return result


def photo():
    raw = BytesIO()
    Image.new("RGB", (40, 30), (23, 109, 173)).save(raw, "JPEG")
    return ("road.jpg", raw.getvalue(), "image/jpeg")


def capture_payload(actor, path, **data):
    response = actor.post(f"{path}/capture", data=data)
    assert response.status_code == 200, response.text
    timestamp = int(time() * 1000)
    return {"id": response.json()["id"], "latitude": 19.15, "longitude": 77.31,
            "accuracy": 8.5, "captured_ms": timestamp, "position_ms": timestamp}


def draft_request(citizen, description="A dangerous pothole near Market Junction in Nanded", language="en", **fields):
    response = citizen.post("/api/drafts", json={"description": description, "language": language, **fields})
    assert response.status_code == 200, response.text
    return response.json()


def confirm(citizen, draft, evidence=False, consent=True):
    path = f"/api/drafts/{draft['id']}"
    data = {"confirmed": str(consent).lower(), "version": draft["version"]}
    if evidence:
        data["capture"] = json.dumps(capture_payload(citizen, path, version=draft["version"]))
    return citizen.post(f"{path}/confirm", data=data, files={"photo": photo()} if evidence else None)


def action(who, record, name, **other):
    return who.post(f"/api/cases/{record['id']}/actions", json={"action": name, **other})


def submit_road(citizen):
    draft = draft_request(citizen, location="Nanded", answers={"anchor": "Market Junction", "segment": "Left lane"})
    result = confirm(citizen, draft, evidence=True)
    assert result.status_code == 200, result.text
    return result.json()


def assign_work(officer, worker, record):
    result = action(officer, record, "assign", worker=worker.get("/api/me").json()["id"])
    assert result.status_code == 200, result.text
    assert action(worker, record, "start").json()["status"] == "IN_PROGRESS"


def complete_road(worker, record):
    assert action(worker, record, "complete", note="The pothole has been patched.").status_code == 422
    path = f"/api/cases/{record['id']}/evidence/AFTER"
    data = {"capture": json.dumps(capture_payload(worker, path))}
    assert worker.post(path, files={"photo": PHOTO}, data=data).status_code == 415
    uploaded = worker.post(path, files={"photo": photo()}, data=data)
    assert uploaded.status_code == 200, uploaded.text
    assert worker.post(path, files={"photo": photo()}, data=data).status_code == 409
    result = action(worker, record, "complete", note="The pothole has been patched.")
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "AWAITING_CITIZEN_VERIFICATION"


@pytest.mark.parametrize("lang,description", [
    ("en", "A pothole near Market Junction."),
    ("hi", "बाजार के पास सड़क पर गड्ढा है।"),
    ("mr", "बाजाराजवळ एक मोठा खड्डा आहे."),
])
def test_multilingual_confirmation_and_isolation(instance, lang, description):
    citizen = client(instance, "citizen")
    draft = draft_request(citizen, description, lang)
    assert draft["fields"]["category"] == "DEMO-C001"
    assert draft["fields"]["questions"][0]["field"] == "location"
    assert confirm(citizen, draft).status_code == 409
    assert confirm(citizen, draft, consent=False).status_code == 422
    completed = citizen.patch(f"/api/drafts/{draft['id']}", json={
        "description": description, "language": lang, "location": "Nanded",
        "answers": {"anchor": "Market Junction", "segment": "Left lane"},
    }).json()
    assert confirm(citizen, draft).status_code == 409
    result = confirm(citizen, completed)
    assert result.status_code == 200, result.text
    record = result.json()
    assert record["status"] == "ASSIGNED"
    assert confirm(citizen, completed).json()["reference"] == record["reference"]
    url = f"/api/cases/{record['reference']}"
    assert client(instance, "neighbor").get(url).status_code == 404
    assert client(instance, "other_officer").get(url).status_code == 404
    assert client(instance, "worker").get(url).status_code == 404
    assert TestClient(instance).get(url).status_code == 401
    with instance.state.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Grievance)) == 1
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.actor == "AI_SYSTEM")) >= 2


def test_evidence_verified_closure_and_dispute(instance):
    citizen, officer, worker = (client(instance, role) for role in ("citizen", "officer", "worker"))
    record = submit_road(citizen)
    assign_work(officer, worker, record)
    complete_road(worker, record)
    path = f"/api/cases/{record['id']}"
    view = citizen.get(path).json()
    assert {entry["kind"] for entry in view["evidence"]} == {"BEFORE", "AFTER"}
    assert all(entry["captured_at"] and entry["accuracy"] == 8.5 and "latitude" not in entry for entry in view["evidence"])
    evidence_url = f"{path}/evidence/{view['evidence'][0]['id']}"
    assert citizen.get(evidence_url).headers["content-type"] == "image/jpeg"
    assert client(instance, "neighbor").get(evidence_url).status_code == 404
    assert action(worker, record, "accept").status_code == 403
    assert action(citizen, record, "reject").status_code == 422
    rejected = action(citizen, record, "reject", note="The left edge is still unsafe.").json()
    assert rejected["status"] == "CORRECTIVE_ACTION"
    assert rejected["work_order"]["cycle"] == 1
    dispute_path = f"{path}/evidence/DISPUTE"
    dispute = capture_payload(citizen, dispute_path)
    assert citizen.post(dispute_path, files={"photo": photo()},
                        data={"capture": json.dumps(dispute)}).status_code == 200
    assert action(citizen, record, "reject", note="Duplicate form request.").status_code == 409
    assign_work(officer, worker, record)
    complete_road(worker, record)
    accepted = action(citizen, record, "accept").json()
    assert accepted["status"] == "CLOSED"
    assert len(accepted["evidence"]) == 4
    with instance.state.sessions() as db:
        assert db.scalar(select(func.count()).select_from(WorkOrder)) == 2
    new_report = submit_road(citizen)
    current = citizen.get(f"/api/cases/{new_report['id']}").json()
    with instance.state.sessions() as db:
        assert current["incident"] != accepted["incident"]
        assert db.get(Incident, current["incident"]).previous == accepted["incident"]


def test_photo_capture_is_bound_to_draft_and_validates_location(instance):
    citizen = client(instance, "citizen")
    answers = {"anchor": "Market Junction", "segment": "Left lane"}
    draft = draft_request(citizen, location="Nanded", answers=answers)
    path = f"/api/drafts/{draft['id']}"
    data = {"confirmed": "true", "version": draft["version"]}
    files = {"photo": photo()}
    assert citizen.post(f"{path}/confirm", data=data, files=files).status_code == 422
    assert client(instance, "neighbor").post(f"{path}/capture", data=data).status_code == 404

    proof = capture_payload(citizen, path, version=draft["version"])
    for invalid in ({"latitude": 91}, {"accuracy": 101}, {"position_ms": proof["captured_ms"] - 16_000}):
        attempt = data | {"capture": json.dumps(proof | invalid)}
        assert citizen.post(f"{path}/confirm", data=attempt, files=files).status_code == 422
    revised = citizen.patch(path, json={"description": "Pothole on the left lane at Market Junction.",
                                       "location": "Nanded", "answers": answers}).json()
    attempt = data | {"version": revised["version"], "capture": json.dumps(proof)}
    assert citizen.post(f"{path}/confirm", data=attempt, files=files).status_code == 409
    submitted = confirm(citizen, revised, evidence=True)
    assert submitted.status_code == 200, submitted.text
    with instance.state.sessions() as db:
        item = db.scalar(select(Evidence))
        assert (item.latitude, item.longitude, item.accuracy) == (19.15, 77.31, 8.5)


def test_protected_review_and_cookie_boundary(instance):
    citizen = client(instance, "citizen")
    protected = draft_request(citizen, "A live wire hangs over the gate.", location="Nanded",
                              answers={"anchor": "North gate", "incident_time": "Today"})
    response = confirm(citizen, protected, evidence=True)
    assert response.status_code == 200, response.text
    record = response.json()
    assert record["status"] == "HUMAN_REVIEW_REQUIRED"
    power = client(instance, "other_officer")
    path = f"/api/cases/{record['id']}"
    view = power.get(path).json()
    assert view["description"] is None and view["facts"] == {} and view["evidence"] == []
    actual = citizen.get(path).json()
    assert power.get(f"{path}/evidence/{actual['evidence'][0]['id']}").status_code == 404
    assert action(power, record, "close", note="Unauthorized early closure").status_code == 409
    assert citizen.post(f"{path}/actions", headers={"X-CivicSetu-Request": "0"}, json={"action": "accept"}).status_code == 403
    worker = client(instance, "power_worker")
    routed = power.post(f"{path}/review", json={"category": "DEMO-C010", "note": "Duty officer verified routing."})
    assert routed.status_code == 200, routed.text
    assign_work(power, worker, record)
    assert action(worker, record, "complete", note="Crew isolated the wire and confirmed the repair.").status_code == 200
    assert action(citizen, record, "accept").json()["status"] == "ACCEPTED"
    assert action(power, record, "close", note="Reviewed citizen confirmation and crew evidence.").json()["status"] == "CLOSED"
