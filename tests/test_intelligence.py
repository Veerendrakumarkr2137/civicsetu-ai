from dataclasses import replace
from datetime import timedelta
import json

from fastapi.testclient import TestClient
import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
import pytest

from backend.accountability import assess, deliver, webhook_signature
from backend.main import create_app
from backend.models import Audit, Grievance, Outbox, WebhookReceipt
from backend.observability import export_traces, trace_payload
from test_workflow import HEADERS, action, assign_work, client, complete_road, confirm, draft_request, instance, submit_road


def test_history_and_incident_boundaries(instance):
    citizen, neighbor, officer = (client(instance, role) for role in ("citizen", "neighbor", "officer"))
    first = submit_road(citizen)
    draft = draft_request(neighbor, "बाजाराजवळ रस्त्यावर मोठा खड्डा आहे.", "mr", location="Nanded",
                          answers={"anchor": "Market Junction", "segment": "Left lane"})
    second = confirm(neighbor, draft).json()
    unrelated = draft_request(neighbor, location="Bhokar", answers={"anchor": "Market Junction", "segment": "Left lane"})
    third = confirm(neighbor, unrelated).json()
    assert len({item["reference"] for item in (first, second, third)}) == 3
    path = lambda item: f"/api/cases/{item['id']}"
    view = officer.get(path(first)).json()
    linked = officer.get(path(second)).json()
    assert view["incident"] == linked["incident"]
    assert officer.get(path(third)).json()["incident"] != view["incident"]
    history = next(event["details"]["history"] for event in linked["timeline"] if event["action"] == "HISTORICAL_RETRIEVAL")
    assert history and all(item["id"].startswith("DEMO-H") for item in history)
    assert officer.post(f"{path(third)}/incident", json={"action": "link", "target": first["reference"]}).status_code == 422
    detached = officer.post(f"{path(second)}/incident", json={"action": "unlink"}).json()
    assert detached["incident"] != view["incident"]
    rejoined = officer.post(f"{path(second)}/incident", json={"action": "link", "target": first["reference"]}).json()
    assert rejoined["incident"] == view["incident"]
    worker = client(instance, "worker")
    for record in (first, second):
        assign_work(officer, worker, record)
        complete_road(worker, record)
    assert action(citizen, first, "accept").json()["status"] == "CLOSED"
    assert action(neighbor, second, "reject", note="The edge is still damaged.").json()["status"] == "CORRECTIVE_ACTION"
    assert citizen.get(path(first)).json()["status"] == "CLOSED"


def test_pre_breach_multi_level_disputes_and_delivery(instance):
    citizen, officer, worker = (client(instance, role) for role in ("citizen", "officer", "worker"))
    record = submit_road(citizen)
    for reason in ("Repair missed the edge.", "The edge remains unsafe."):
        assign_work(officer, worker, record)
        complete_road(worker, record)
        assert action(citizen, record, "reject", note=reason).status_code == 200
    sessions = instance.state.sessions
    with sessions() as db:
        row = db.get(Grievance, record["id"])
        shortly_before = row.deadline - timedelta(hours=12)
        later = row.deadline + timedelta(hours=51)
    assert assess(sessions, shortly_before) == 1
    path = f"/api/cases/{record['id']}"
    view = officer.get(path).json()
    assert view["risk"] == "AT_RISK"
    assert view["risk_factors"]["historical_cases"] == 4
    assert {event["trigger"] for event in view["escalations"]} == {"OFFICER_REMINDER", "PRE_BREACH_ALERT", "REPEATED_REJECTIONS"}
    assess(sessions, later)
    assess(sessions, later)
    settings = instance.state.test_settings
    assert deliver(sessions, settings, later) > 0
    assert deliver(sessions, settings, later) == 0
    view = officer.get(path).json()
    assert view["risk"] == "BREACHED"
    kinds = {event["trigger"] for event in view["escalations"]}
    assert {"SLA_VIOLATION", "LEVEL_2_ESCALATION", "ADMIN_INTERVENTION"} <= kinds
    assert len(view["escalations"]) == len(kinds)
    assert all(item["delivery"] == "SIMULATED_DELIVERED" for item in view["escalations"])
    with sessions.begin() as db:
        entry = db.scalar(select(Audit).where(Audit.actor == "AI_SYSTEM"))
        entry.actor = "changed"
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()


def test_provider_failure_and_editable_transcript(instance, monkeypatch):
    settings = replace(instance.state.test_settings, ai_url="https://inference.example.invalid",
                       chat_model="test-chat-model", speech_model="test-speech-model")
    app = create_app(settings)
    citizen = client(app, "citizen")

    def unavailable(*args, **kwargs):
        raise httpx.ConnectError("Provider unreachable")

    def speech(*args, **kwargs):
        return {"text": "There is a pothole near Market Junction."}

    monkeypatch.setattr("backend.intake.provider", unavailable)
    monkeypatch.setattr("backend.main.provider", speech)
    audio = {"audio": ("report.wav", b"test-audio-contract", "audio/wav")}
    transcript = citizen.post("/api/transcribe", files=audio, data={"language": "en"})
    assert transcript.status_code == 200
    edited = transcript.json()["text"] + " The left lane is blocked."
    draft = draft_request(citizen, edited, location="Nanded", answers={"anchor": "Market Junction", "segment": "Left lane"})
    assert draft["fields"]["description"] == edited
    assert draft["fields"]["review"]
    assert "Model unavailable" in draft["fields"]["classification_reason"]
    monkeypatch.setattr("backend.main.provider", unavailable)
    assert citizen.post("/api/transcribe", files=audio, data={"language": "en"}).status_code == 503
    assert citizen.get("/api/drafts").json()[0]["id"] == draft["id"]
    assert confirm(citizen, draft).json()["status"] == "HUMAN_REVIEW_REQUIRED"


def test_signed_webhook_retry_and_safe_trace_payload(instance, monkeypatch):
    settings = replace(instance.state.test_settings, webhook_url="https://simulation.example.invalid",
                       webhook_secret="a-local-test-secret", langfuse_url="https://trace.example.invalid",
                       langfuse_public="pk-test", langfuse_secret="sk-test")
    app = create_app(settings)
    sessions = app.state.sessions
    citizen = client(app, "citizen")
    record = submit_road(citizen)
    with sessions() as db:
        notice = db.scalar(select(Outbox.notice))
        stamp = db.get(Outbox, notice).next_attempt + timedelta(seconds=10)

    def unavailable(*args, **kwargs):
        raise httpx.ConnectError("The receiver is temporarily unavailable")

    monkeypatch.setattr("backend.accountability.simulate_delivery", unavailable)
    assert deliver(sessions, settings, stamp) == 0
    with sessions() as db:
        item = db.get(Outbox, notice)
        assert item.status == "RETRY" and item.attempts == 1

    receiver = TestClient(app)
    payload = json.dumps({"notice": notice, "channel": "simulation"}).encode()
    assert receiver.post("/api/webhooks/mock", content=payload).status_code == 403
    signature = {"X-CivicSetu-Signature": webhook_signature(payload, settings.webhook_secret)}
    for _ in range(2):
        assert receiver.post("/api/webhooks/mock", content=payload, headers=signature).json() == {"simulated": True}
    with sessions() as db:
        assert db.get(WebhookReceipt, notice)
        rows = list(db.scalars(select(Audit).where(Audit.actor == "AI_SYSTEM").order_by(Audit.id)))
    exported = json.dumps(trace_payload(rows))
    assert rows[0].correlation in exported
    assert "Market Junction" not in exported and record["reference"] not in exported

    trace_path = "/api/admin/workflow-traces"
    assert receiver.get(trace_path).status_code == 401
    assert citizen.get(trace_path).status_code == 403
    traces = client(app, "admin").get(trace_path).json()
    trace = next(item for item in traces if item["reference"] == record["reference"])
    assert trace["steps"][0]["action"] == "UNDER_ANALYSIS"
    assert any(step["action"] == "HISTORICAL_RETRIEVAL" for step in trace["steps"])
    assert "Market Junction" not in json.dumps(traces)

    def local_receiver(receiver_settings, identifier):
        body = json.dumps({"notice": identifier, "channel": "simulation"}).encode()
        header = {"X-CivicSetu-Signature": webhook_signature(body, receiver_settings.webhook_secret)}
        assert receiver.post("/api/webhooks/mock", content=body, headers=header).status_code == 200

    monkeypatch.setattr("backend.accountability.simulate_delivery", local_receiver)
    assert deliver(sessions, settings, stamp + timedelta(minutes=1)) > 0
    with sessions() as db:
        assert db.get(Outbox, notice).status == "SIMULATED_DELIVERED"

    def otlp(url, **request):
        assert url.endswith("/api/public/otel/v1/traces")
        assert request["headers"]["x-langfuse-ingestion-version"] == "4"
        assert request["json"]["resourceSpans"]
        return httpx.Response(200, json={}, request=httpx.Request("POST", url))

    monkeypatch.setattr("backend.observability.httpx.post", otlp)
    assert export_traces(sessions, settings) == len(rows)
    assert export_traces(sessions, settings) == 0


def test_admin_configuration_and_case_policy_snapshot(instance):
    citizen, admin, officer, worker = (client(instance, role) for role in ("citizen", "admin", "officer", "worker"))
    existing = submit_road(citizen)
    policy_url = "/api/admin/policies/DEMO-C001"
    assert officer.get(policy_url).status_code == 403
    before = admin.get(policy_url).json()
    change = before | {"risk_fraction": 0.7, "rejection_threshold": 3}
    assert admin.put(policy_url, json=change).json() == change
    newer = submit_road(citizen)
    assert citizen.get(f"/api/cases/{existing['id']}").json()["policy"]["risk_fraction"] == before["risk_fraction"]
    assert citizen.get(f"/api/cases/{newer['id']}").json()["policy"]["risk_fraction"] == 0.7
    assign_work(officer, worker, existing)
    update = {"email": "worker@civicsetu.test", "role": "worker", "department": "DEMO-D001",
              "division": "DEMO-D001-DIV", "active": False}
    assert admin.post("/api/admin/staff", json=update).status_code == 200
    assert worker.get(f"/api/cases/{existing['id']}").status_code == 404
