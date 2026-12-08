from collections import Counter

from fastapi.testclient import TestClient

from backend.catalog import DEMO_ORG
from backend.geography import SNAPSHOT, import_snapshot, read_snapshot, seed_demo_regions
from backend.models import Profile
from sqlalchemy import select

from test_workflow import HEADERS, client, confirm, instance


def regional_account(app, state, department, role):
    browser = TestClient(app, headers=HEADERS)
    response = browser.post(f"/api/auth/demo/region/{state}/{department}/{role}")
    assert response.status_code == 200, response.text
    return browser


def regional_draft(citizen, region):
    return citizen.post("/api/drafts", json={
        "description": "There is a pothole near Market Junction.", "region": region,
        "answers": {"anchor": "Market Junction", "segment": "Left lane"},
    })


def test_directory_coverage_and_links():
    rows = list(read_snapshot(SNAPSHOT))
    assert Counter(row["kind"] for row in rows) == {"state": 36, "district": 790, "subdistrict": 7112, "hobli": 857}
    by_id = {row["id"]: row for row in rows}
    assert by_id["H-KA-200102"]["path"] == "/S-29/D-525/T-5542/H-KA-200102/"
    assert len({row["parent"] for row in rows if row["kind"] == "hobli"}) == 240


def test_regional_intake_permissions_and_coverage_management(instance):
    with instance.state.sessions.begin() as db:
        import_snapshot(db, SNAPSHOT)
        demo = db.scalar(select(Profile).where(Profile.email == "citizen@civicsetu.test"))
        seed_demo_regions(db, DEMO_ORG, demo.password_hash)
    citizen, admin = client(instance, "citizen"), client(instance, "admin")
    karnataka = regional_account(instance, "S-29", "DEMO-D001", "officer")
    other_department = regional_account(instance, "S-29", "DEMO-D002", "officer")
    maharashtra = regional_account(instance, "S-27", "DEMO-D001", "supervisor")
    karnataka_supervisor = regional_account(instance, "S-29", "DEMO-D001", "supervisor")
    assert len(citizen.get("/api/regions").json()) == 36
    assert regional_draft(citizen, "D-525").status_code == 422
    assert regional_draft(citizen, "made-up-region").status_code == 422
    assert regional_draft(citizen, "D-482").json()["fields"]["ready"]
    draft = regional_draft(citizen, "H-KA-200102").json()
    assert draft["fields"]["coverage"]
    result = confirm(citizen, draft)
    assert result.status_code == 200, result.text
    case = result.json()
    assert case["division"] == "Karnataka dispatch" and case["status"] == "ASSIGNED"
    assert [item["name"] for item in case["geography"]] == ["Karnataka", "Bengaluru Urban", "Bengaluru North", "Kasaba-2"]
    case_path = f"/api/cases/{case['id']}"
    assert maharashtra.get(case_path).status_code == other_department.get(case_path).status_code == 404
    assert karnataka.get(case_path).status_code == karnataka_supervisor.get(case_path).status_code == 200
    assert len(admin.get("/api/cases?region=S-29&department=DEMO-D001").json()) == 1
    assert admin.get("/api/metrics?region=S-27").json()["total"] == 0
    assert citizen.get("/api/metrics?region=S-29").json()["total"] == 1
    settings = "/api/admin/regional-routes"
    rule = {"department": "DEMO-D001", "region": "D-525", "division": "DEMO-D001-S-29", "active": False}
    assert karnataka.put(settings, json=rule).status_code == 403
    assert admin.put(settings, json=rule | {"division": "DEMO-D002-S-29"}).status_code == 422
    assert admin.put(settings, json=rule).status_code == 200
    assert admin.get(settings, params={"department": "DEMO-D001", "region": "H-KA-200102"}).json()["effective"] is None
    blocked = regional_draft(citizen, "H-KA-200102").json()
    assert blocked["fields"]["coverage"] is False
    pending = confirm(citizen, blocked).json()
    assert pending["status"] == "HUMAN_REVIEW_REQUIRED" and pending["department"] is None
    assert karnataka.get(case_path).json()["status"] == "ASSIGNED"
    assert admin.put(settings, json=rule | {"region": "H-KA-200102", "active": True}).status_code == 200
    assert regional_draft(citizen, "H-KA-200102").json()["fields"]["coverage"]
