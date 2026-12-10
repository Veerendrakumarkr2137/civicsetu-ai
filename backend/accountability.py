import argparse
from datetime import timedelta
from hashlib import sha256
import hmac
import json
import logging
from math import ceil
from time import sleep
from uuid import uuid4

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError

from .case_reviews import assess_reviews
from .cases import SYSTEM, active_order, assigned_officer, audit, citizen_disputes, eligible_staff, notice, notify_citizen, open_reviews
from .config import Settings
from .db import database, now
from .models import Escalation, Grievance, History, Incident, Notice, Outbox, Risk, WebhookReceipt


LOGGER = logging.getLogger("civicsetu.accountability")
FINISHED_WORK = {"AWAITING_CITIZEN_VERIFICATION", "ACCEPTED"}


def hours(delta):
    return delta.total_seconds() / 3600


def evaluate(db, case, when):
    base = [History.category == case.category, History.hours.is_not(None)]
    history = [] if case.region else list(db.scalars(select(History.hours).where(*base, History.location == case.location)))
    history_scope = "legacy taluka"
    if len(history) < 3:
        history = list(db.scalars(select(History.hours).where(*base)))
        history_scope = "category-wide history"
    history.sort()
    p75 = history[max(0, ceil(len(history) * 0.75) - 1)] if history else None
    elapsed = max(0, hours(when - case.created))
    remaining = hours(case.deadline - when)
    workload = db.scalar(select(func.count()).select_from(Grievance).where(
        Grievance.org == case.org, Grievance.department == case.department,
        Grievance.status.not_in(FINISHED_WORK | {"CLOSED"}),
        *([Grievance.division == case.division] if case.region else []),
    )) if case.department else 0
    stage_remaining = {"IN_PROGRESS": .55, "CORRECTIVE_ACTION": .8}.get(case.status, .85)
    incident = db.get(Incident, case.incident) if case.incident else None
    recurrence = bool(incident and incident.previous)
    workload_factor = min(1.5, 1 + max(0, workload - 5) * .035)
    projected = round(p75 * stage_remaining * workload_factor * (1.15 if recurrence else 1), 1) if p75 is not None else None
    factors = {
        "remaining_hours": round(remaining, 1), "historical_cases": len(history),
        "historical_p75_hours": p75, "projected_work_hours": projected, "department_open_work": workload,
        "historical_scope": history_scope, "workload_scope": "receiving division" if case.region else "department",
        "recurrence": recurrence, "current_stage": case.status,
    }
    if remaining <= 0:
        return "BREACHED", factors
    eligible = elapsed >= case.policy["risk_fraction"] * case.policy["hours"]
    return ("AT_RISK" if eligible and projected is not None and projected > remaining and case.status not in FINISHED_WORK
            else "ON_TRACK"), factors


def escalation(db, case, trigger, level, role, message, factors, when, correlation):
    if db.scalar(select(Escalation.id).where(Escalation.grievance == case.id, Escalation.trigger == trigger)):
        return False
    members = eligible_staff(db, case, role) if role not in {"officer", "citizen"} else []
    authority = assigned_officer(db, case) if role == "officer" else (members[0].profile if len(members) == 1 else None)
    notification = notify_citizen(db, case, message) if role == "citizen" else notice(db, case, authority, message)
    db.add(Escalation(grievance=case.id, trigger=trigger, level=level, authority=authority, deadline=case.deadline,
                      state=case.status, factors=dict(factors, notice=notification), created=when))
    audit(db, case, SYSTEM, trigger, correlation, model="sla-statistical-baseline",
          reason=message, policy=case.category, outcome="queued" if notification else "No designated authority",
          factors=factors)
    return True


def assess_one(db, case, when):
    correlation = uuid4().hex
    level, factors = evaluate(db, case, when)
    record = db.get(Risk, case.id)
    previous = record.level if record else None
    if record:
        record.level, record.factors, record.updated = level, factors, when
    else:
        db.add(Risk(grievance=case.id, level=level, factors=factors, updated=when))
    if previous != level:
        audit(db, case, SYSTEM, "SLA_ASSESSED", correlation, model="sla-statistical-baseline",
              reason="Compared historical duration and remaining work against the deadline.", outcome=level, factors=factors)
    policy = case.policy
    if case.status not in FINISHED_WORK and hours(when - case.created) >= policy["reminder_fraction"] * policy["hours"]:
        escalation(db, case, "OFFICER_REMINDER", 0, "officer", "Progress check due.", factors, when, correlation)
    if level == "AT_RISK":
        escalation(db, case, "PRE_BREACH_ALERT", 1, "supervisor", "Historical workload indicates a possible deadline breach.", factors, when, correlation)
    if level == "BREACHED":
        if escalation(db, case, "SLA_VIOLATION", 1, "supervisor", "The grievance SLA was breached.", factors, when, correlation):
            notify_citizen(db, case, "The service deadline passed. Your grievance remains active.")
        if hours(when - case.deadline) >= policy["level_2_hours"]:
            escalation(db, case, "LEVEL_2_ESCALATION", 2, "admin", "An overdue case requires platform review.", factors, when, correlation)
        if hours(when - case.deadline) >= policy["level_3_hours"]:
            escalation(db, case, "ADMIN_INTERVENTION", 3, "admin", "An overdue case requires administrative intervention.", factors, when, correlation)
    if case.rejected >= policy["rejection_threshold"] and citizen_disputes(db, case) >= policy["rejection_threshold"]:
        escalation(db, case, "REPEATED_REJECTIONS", 1, "supervisor", "Repeated citizen disputes require supervisor review.", factors, when, correlation)
    if case.status == "AWAITING_CITIZEN_VERIFICATION":
        order = active_order(db, case)
        if order and order.completed and hours(when - order.completed) >= policy["verification_hours"]:
            escalation(db, case, f"VERIFICATION_REMINDER_{case.rejected}", 0, "citizen",
                       "Please review the recorded completion evidence.", factors, when, correlation)


def assess(sessions, when=None):
    when = when or now()
    cursor = ""
    total = 0
    while True:
        with sessions() as db:
            batch = list(db.scalars(select(Grievance.id).where(
                Grievance.id > cursor, or_(Grievance.status != "CLOSED", open_reviews(Grievance.id).exists()),
            ).order_by(Grievance.id).limit(100)))
        if not batch:
            return total
        for identifier in batch:
            try:
                with sessions.begin() as db:
                    case = db.scalar(select(Grievance).where(Grievance.id == identifier).with_for_update(skip_locked=True))
                    if case:
                        assess_reviews(db, case, when, uuid4().hex)
                        if case.deadline and case.policy.get("hours") and case.status != "CLOSED":
                            assess_one(db, case, when)
                        total += 1
            except SQLAlchemyError as error:
                LOGGER.warning("Case assessment will be retried on the next pass (%s)", type(error).__name__)
        cursor = batch[-1]


def webhook_signature(body: bytes, secret: str):
    return hmac.new(secret.encode(), body, sha256).hexdigest()


def receive_simulation(db, identifier):
    delivery = db.get(Outbox, identifier)
    if not delivery or not db.get(Notice, identifier):
        return False
    if db.get(WebhookReceipt, identifier) is None:
        db.add(WebhookReceipt(notice=identifier))
    return True


def simulate_delivery(settings, identifier):
    if not settings.webhook_secret:
        raise ValueError("MissingWebhookSecret")
    payload = json.dumps({"notice": identifier, "channel": "simulation"}, separators=(",", ":")).encode()
    response = httpx.post(settings.webhook_url, content=payload, timeout=5,
                          headers={"Content-Type": "application/json", "X-CivicSetu-Signature": webhook_signature(payload, settings.webhook_secret)})
    response.raise_for_status()
    if response.json().get("simulated") is not True:
        raise ValueError("InvalidMockReceipt")


def deliver(sessions, settings, when=None):
    when = when or now()
    with sessions() as db:
        items = list(db.scalars(select(Outbox.notice).where(
            Outbox.status.in_(["PENDING", "RETRY"]), Outbox.next_attempt <= when
        ).order_by(Outbox.next_attempt).limit(150)))
    succeeded = 0
    for identifier in items:
        failure = None
        if settings.webhook_url:
            try:
                simulate_delivery(settings, identifier)
            except (httpx.HTTPError, ValueError) as error:
                failure = type(error).__name__
        try:
            with sessions.begin() as db:
                item = db.scalar(select(Outbox).where(Outbox.notice == identifier).with_for_update(skip_locked=True))
                if not item or item.status not in {"PENDING", "RETRY"} or item.next_attempt > when:
                    continue
                item.attempts += 1
                if not settings.webhook_url and not receive_simulation(db, identifier):
                    failure = "MissingNotice"
                item.last_error = failure
                item.status = ("FAILED" if item.attempts >= 4 else "RETRY") if failure else "SIMULATED_DELIVERED"
                item.next_attempt = when + timedelta(seconds=30 * 2 ** (item.attempts - 1))
                if not failure:
                    succeeded += 1
        except SQLAlchemyError as error:
            LOGGER.warning("Notification will be retried on the next pass (%s)", type(error).__name__)
    return succeeded


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=int, default=30)
    args = parser.parse_args()
    settings = Settings.from_env()
    _, sessions = database(settings.database)
    logging.basicConfig(level=logging.INFO)
    while True:
        try:
            checked, sent = assess(sessions), deliver(sessions, settings)
            from .observability import export_traces
            traces = export_traces(sessions, settings)
            LOGGER.info("Assessed %s cases, simulated %s deliveries, exported %s events", checked, sent, traces)
        except (SQLAlchemyError, httpx.HTTPError) as error:
            LOGGER.warning("Accountability pass failed (%s)", type(error).__name__)
            if args.once:
                raise SystemExit(1) from error
        if args.once:
            break
        sleep(max(5, args.interval))


if __name__ == "__main__":
    main()
