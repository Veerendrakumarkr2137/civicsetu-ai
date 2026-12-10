from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.orm import Session

from .auth import Actor, check_role
from .db import iso, now
from .department_flow import AUTHORITY_NAMES, REGIONAL_AUTHORITIES, department_rank, supervised
from .geography import region_path, serialize_region
from .models import (Audit, CaseReview, Category, CitizenIdentity, Department, Division, Draft, Escalation, Evidence,
                     Feedback, Grievance, Membership, Notice, Outbox, Profile, Region, Risk, WorkOrder)


SYSTEM = Actor("AI_SYSTEM", "CivicSetu workflow", "system")
TERMINAL = {"CLOSED"}
TRANSITIONS = {
    "SUBMITTED": {"UNDER_ANALYSIS"},
    "UNDER_ANALYSIS": {"ASSIGNED", "HUMAN_REVIEW_REQUIRED"},
    "HUMAN_REVIEW_REQUIRED": {"ASSIGNED"},
    "ASSIGNED": {"IN_PROGRESS", "REOPENED"},
    "IN_PROGRESS": {"WORK_COMPLETED", "AWAITING_SUPERVISOR_VERIFICATION", "REOPENED"},
    "AWAITING_SUPERVISOR_VERIFICATION": {"WORK_COMPLETED", "REOPENED"},
    "WORK_COMPLETED": {"AWAITING_CITIZEN_VERIFICATION"},
    "AWAITING_CITIZEN_VERIFICATION": {"ACCEPTED", "DISPUTED", "REOPENED"},
    "ACCEPTED": {"CLOSED", "REOPENED"},
    "CLOSED": {"REOPENED"},
    "DISPUTED": {"REOPENED"},
    "REOPENED": {"CORRECTIVE_ACTION"},
    "CORRECTIVE_ACTION": {"IN_PROGRESS", "REOPENED"},
}
TRIAGE_PRIORITY = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}


def triage(category, impact, urgent):
    if urgent:
        return 0, "Reported immediate safety risk."
    priority = TRIAGE_PRIORITY.get(str(category.escalation.get("priority", "")).upper(), 2) if category else 2
    if impact in {"community", "essential"} and priority > 1:
        return 1, "Reported community impact or essential service disruption."
    return priority, "Service category priority." if category else "Priority pending classification."


def milestone_due(case, when, name):
    default = 24
    cap = (.25, 2, 24, 48) if name == "acknowledgement_hours" else (1, 8, 48, 72)
    configured = case.policy.get(name, default if name == "acknowledgement_hours" else 48)
    return when + timedelta(hours=min(configured, cap[case.priority]))


def open_reviews(case_id):
    return select(CaseReview).where(CaseReview.grievance == case_id, CaseReview.status.in_(["OPEN", "ACKNOWLEDGED"]))


def set_priority(db, case, actor, priority, note, correlation):
    if case.status == "CLOSED":
        raise HTTPException(409, "This grievance is closed.")
    previous = case.priority
    case.priority, case.priority_reason, case.updated = priority, note, now()
    if case.acknowledgement_due and not case.acknowledged_at:
        case.acknowledgement_due = min(case.acknowledgement_due, milestone_due(case, case.updated, "acknowledgement_hours"))
    if case.progress_due:
        case.progress_due = min(case.progress_due, milestone_due(case, case.updated, "progress_hours"))
    audit(db, case, actor, "PRIORITY_REVIEWED", correlation, previous=previous, priority=priority, note=note)
    notify_citizen(db, case, "An officer reviewed the priority of your grievance.")


def audit(db, case, actor, action, correlation, **details):
    db.add(Audit(grievance=case.id if case else None, actor=actor.id, role=actor.role,
                 action=action, state=case.status if case else None, details=details, correlation=correlation))


def transition(db, case, state, actor, correlation, **details):
    if state not in TRANSITIONS.get(case.status, set()):
        raise HTTPException(409, "This action is unavailable at the current stage.")
    case.status = state
    case.updated = now()
    audit(db, case, actor, state, correlation, **details)


def scope(actor):
    if actor.role == "citizen":
        return exists().where(CitizenIdentity.grievance == Grievance.id, CitizenIdentity.citizen == actor.id)
    filters = [Grievance.org == actor.org]
    if not actor.sensitive:
        filters.extend([Grievance.sensitive.is_(False), Grievance.hide_identity.is_(False)])
    if actor.role in {"officer", "supervisor", "worker"}:
        filters.append(Grievance.department == actor.department)
    if actor.role in REGIONAL_AUTHORITIES:
        boundary = select(Region.path).where(Region.id == actor.region).correlate(None).scalar_subquery()
        filters.append(exists().where(Region.id == Grievance.region, Region.path.like(boundary + "%")))
        if actor.role == "department_head":
            filters.append(Grievance.department == actor.department)
    if actor.role in {"officer", "worker"} or (actor.role == "supervisor" and actor.division):
        filters.append(Grievance.division == actor.division)
    if actor.role == "worker":
        filters.append(exists().where(WorkOrder.grievance == Grievance.id, WorkOrder.worker == actor.id,
                                      WorkOrder.cycle == Grievance.rejected))
    return and_(*filters)


def get_case(db, actor, identifier, lock=False):
    query = select(Grievance).where(
        scope(actor), or_(Grievance.id == identifier, Grievance.reference == identifier.upper())
    )
    case = db.scalar(query.with_for_update() if lock else query)
    if not case:
        raise HTTPException(404, "Grievance not found.")
    return case


def get_draft(db: Session, actor: Actor, identifier: str, lock=False) -> Draft:
    check_role(actor, "citizen")
    query = select(Draft).where(Draft.id == identifier, Draft.citizen == actor.id)
    draft = db.scalar(query.with_for_update() if lock else query)
    if not draft:
        raise HTTPException(404, "Draft not found.")
    return draft


def eligible_staff(db, case, role):
    filters = [Membership.org == case.org, Membership.role == role, Membership.active.is_(True), Profile.active.is_(True)]
    if role in {"officer", "worker", "supervisor", "department_head"}:
        filters.append(Membership.department == case.department)
    if role in REGIONAL_AUTHORITIES:
        ancestry = [item.id for item in region_path(db, case.region)] if case.region else []
        filters.append(Membership.region.in_(ancestry))
    if role in {"officer", "worker"}:
        filters.append(Membership.division == case.division)
    if role == "supervisor":
        filters.append(or_(Membership.division.is_(None), Membership.division == case.division))
    if case.sensitive or case.hide_identity:
        filters.append(Membership.sensitive.is_(True))
    return db.execute(select(Membership.profile, Profile.name).join(
        Profile, Profile.id == Membership.profile
    ).where(*filters).order_by(Profile.name, Profile.id)).all()


def notice(db, case, recipient, message):
    if not recipient:
        return
    record = Notice(grievance=case.id, recipient=recipient, message=f"{case.reference} · {message}")
    db.add(record)
    db.flush()
    db.add(Outbox(notice=record.id))
    return record.id


def notify_citizen(db, case, message):
    return notice(db, case, db.get(CitizenIdentity, case.id).citizen, message)


def assigned_officer(db, case):
    if case.officer and case.officer in {row.profile for row in eligible_staff(db, case, "officer")}:
        return case.officer
    return None


def active_order(db, case):
    return db.scalar(select(WorkOrder).where(WorkOrder.grievance == case.id, WorkOrder.cycle == case.rejected))


def citizen_disputes(db, case):
    return db.scalar(select(func.count()).select_from(Feedback).where(
        Feedback.grievance == case.id, Feedback.decision == "reject"
    ))


FIELD_STAGES = {"ASSIGNED", "CORRECTIVE_ACTION", "IN_PROGRESS", "AWAITING_SUPERVISOR_VERIFICATION"}


def field_teams(db, case):
    supervisors = [row.profile for row in eligible_staff(db, case, "supervisor")]
    return db.execute(select(Membership.profile, Membership.supervisor).join(Profile, Profile.id == Membership.profile).where(
        Membership.org == case.org, Membership.department == case.department, Membership.division == case.division,
        Membership.role == "worker", Membership.active.is_(True), Profile.active.is_(True),
        Membership.supervisor.in_(supervisors),
    )).all()


def assigned_team_is_active(db, case, order):
    return bool(order and order.worker and order.supervisor and (order.worker, order.supervisor) in field_teams(db, case))


def dispatch_work(db, case, correlation):
    if not supervised(case) or case.status not in {"ASSIGNED", "CORRECTIVE_ACTION"}:
        return
    order = active_order(db, case)
    if order and order.status != "UNASSIGNED":
        return
    candidates = field_teams(db, case)
    if not candidates:
        return
    loads = dict(db.execute(select(WorkOrder.worker, func.count()).where(
        WorkOrder.worker.in_([row.profile for row in candidates]),
        WorkOrder.status.in_(["ASSIGNED", "IN_PROGRESS", "PENDING_VERIFICATION"]),
    ).group_by(WorkOrder.worker)).all()) if len(candidates) > 1 else {}
    worker, supervisor = min(candidates, key=lambda row: (loads.get(row.profile, 0), row.profile))
    if not order:
        order = WorkOrder(grievance=case.id, cycle=case.rejected)
        db.add(order)
    order.worker, order.supervisor, order.status = worker, supervisor, "ASSIGNED"
    case.updated = now()
    audit(db, case, SYSTEM, "FIELD_TEAM_ASSIGNED", correlation, cycle=case.rejected, worker=worker, supervisor=supervisor)
    notice(db, case, supervisor, "A work order was assigned to your team. Capture the before photo.")
    notice(db, case, worker, "A work order was assigned to you. Start after your supervisor records the before photo.")
    notify_citizen(db, case, "A supervisor and field worker were assigned to your grievance.")


def reconcile_field_assignment(db, case, correlation):
    if not supervised(case) or case.status not in FIELD_STAGES:
        return
    order = active_order(db, case)
    if not order or order.status == "UNASSIGNED":
        dispatch_work(db, case, correlation)
        return
    candidates = field_teams(db, case)
    if candidates and (order.worker, order.supervisor) not in candidates:
        instructions = "The previous team is unavailable. Inspect the site and capture new photos for this work cycle."
        if order.instructions:
            instructions = f"{instructions}\n{order.instructions}"
        audit(db, case, SYSTEM, "FIELD_TEAM_REPLACED", correlation, previous_cycle=order.cycle,
              reason="The previous field team no longer has an eligible assignment.")
        corrective_work(db, case, SYSTEM, instructions, correlation)


def supervisor_photo(db, case, order, kind):
    return bool(order and order.supervisor and db.scalar(select(Evidence.id).where(
        Evidence.grievance == case.id, Evidence.cycle == order.cycle, Evidence.uploader == order.supervisor,
        Evidence.kind == kind, Evidence.captured_at.is_not(None),
    ).limit(1)))


def apply_route(db, case, category, mapping):
    case.category = category.id
    case.sensitive = category.sensitive
    case.hide_identity = category.hide_identity
    case.policy = dict(category.escalation, auto_close=category.auto_close, photo_required=category.photo_required,
                       provenance=category.provenance, hours=category.sla_hours,
                       department_flow=bool(case.region and department_rank(category.department) is not None))
    if not case.deadline:
        case.deadline = case.created + timedelta(hours=category.sla_hours)
    if not case.original_deadline:
        case.original_deadline = case.deadline
    if not mapping:
        return
    case.department, case.division, case.subdivision = mapping.department, mapping.division, mapping.subdivision
    officers = eligible_staff(db, case, "officer")
    case.officer = officers[0].profile if len(officers) == 1 else None


def submit(db, actor, draft, category, mapping, correlation):
    if draft.grievance:
        return db.get(Grievance, draft.grievance), False
    fields = draft.fields
    if not fields.get("ready"):
        raise HTTPException(409, "Complete the required details before confirming.")
    case = Grievance(
        reference=f"GRV-{uuid4().hex[:12].upper()}", org=draft.org, language=fields["language"],
        description=fields["description"], location=fields["location"], facts=fields["answers"], region=fields.get("region"),
        status="SUBMITTED", sensitive=True, hide_identity=True, policy={}, created=now(),
        request_key=sha256(f"{actor.id}:{draft.id}".encode()).hexdigest(),
        impact=fields.get("impact", "unspecified"),
    )
    case.priority, case.priority_reason = triage(category, case.impact, fields.get("urgent", False))
    db.add(case)
    db.flush()
    db.add(CitizenIdentity(grievance=case.id, citizen=actor.id))
    draft.grievance = case.id
    audit(db, case, actor, "SUBMITTED", correlation)
    transition(db, case, "UNDER_ANALYSIS", SYSTEM, correlation, model=fields["model"], confidence=fields["confidence"],
               reason=fields["classification_reason"])
    if category:
        apply_route(db, case, category, mapping)
        if fields["review"]:
            case.hide_identity = True
            warned_officers = eligible_staff(db, case, "officer")
            case.officer = warned_officers[0].profile if len(warned_officers) == 1 else None
    checks = [reason for required, reason in (
        (case.priority == 0, "Immediate safety risk requires a human decision."),
        (case.sensitive, "The category or unclassified intake requires sensitive-case review."),
        (case.hide_identity, "Identity protection is enabled."),
        (not mapping, "The service has no verified route for this location."),
        (not case.officer and not supervised(case), "No eligible receiving officer was selected."),
        (fields["review"] and case.priority != 0 and not case.sensitive,
         "The intake policy requires the category to be checked."),
    ) if required]
    review = bool(checks)
    case.acknowledgement_due = milestone_due(case, case.created, "acknowledgement_hours")
    audit(db, case, SYSTEM, "PRIORITY_SET", correlation, priority=case.priority, reason=case.priority_reason)
    state = "HUMAN_REVIEW_REQUIRED" if review else "ASSIGNED"
    transition(db, case, state, SYSTEM, correlation, model=fields["model"], policy=case.category,
               reason=" ".join(checks) if review else "Category and regional routing passed the policy checks.",
               department=case.department, division=case.division, region=case.region, outcome=state)
    if case.officer:
        notice(db, case, case.officer, "New grievance for your division.")
    elif review:
        for member in eligible_staff(db, case, "admin"):
            notice(db, case, member.profile, "Grievance needs routing review.")
    notify_citizen(db, case, "Your grievance has been recorded.")
    dispatch_work(db, case, correlation)
    return case, True


def acknowledge(db, case, actor, correlation):
    if not case.acknowledged_at:
        case.acknowledged_at = now()
        case.progress_due = milestone_due(case, case.acknowledged_at, "progress_hours")
        audit(db, case, actor, "GRIEVANCE_ACKNOWLEDGED", correlation)
        notify_citizen(db, case, "The responsible office acknowledged your grievance.")


def record_progress(case, when):
    case.last_progress_at = when
    case.progress_due = milestone_due(case, when, "progress_hours")


def corrective_work(db, case, actor, note, correlation):
    order = active_order(db, case)
    if case.status == "CORRECTIVE_ACTION" and order and order.status == "UNASSIGNED":
        audit(db, case, actor, "CORRECTIVE_INSTRUCTIONS_RECORDED", correlation, previous=order.instructions, note=note)
        order.instructions = note
        case.progress_due = milestone_due(case, now(), "progress_hours")
        dispatch_work(db, case, correlation)
        return
    if order and order.status != "COMPLETED":
        order.status = "SUPERSEDED"
    transition(db, case, "REOPENED", actor, correlation, reason="Corrective work was requested.")
    case.rejected += 1
    db.add(WorkOrder(grievance=case.id, cycle=case.rejected, instructions=note))
    transition(db, case, "CORRECTIVE_ACTION", SYSTEM, correlation, reason="Created a corrective work order.")
    case.progress_due = milestone_due(case, now(), "progress_hours")
    if supervised(case):
        dispatch_work(db, case, correlation)
    else:
        notice(db, case, assigned_officer(db, case), "Assign the corrective work order.")
    notify_citizen(db, case, "Your grievance reopened and corrective work was requested.")


def change_case(db, actor, case, action, correlation, note="", worker=None):
    order = active_order(db, case)
    if action == "acknowledge":
        check_role(actor, "officer", "supervisor")
        if case.status not in {"ASSIGNED", "CORRECTIVE_ACTION", "HUMAN_REVIEW_REQUIRED", "IN_PROGRESS"}:
            raise HTTPException(409, "This grievance is unavailable for acknowledgement.")
        if supervised(case) and case.status != "HUMAN_REVIEW_REQUIRED" and (
            actor.role != "supervisor" or not order or order.supervisor != actor.id or not assigned_team_is_active(db, case, order)
        ):
            raise HTTPException(403, "Only the assigned supervisor can acknowledge supervised field work.")
        acknowledge(db, case, actor, correlation)
    elif action == "assign":
        check_role(actor, "officer", "supervisor", "admin")
        if supervised(case):
            raise HTTPException(409, "This grievance uses automatic assignment to a configured field team.")
        if case.status not in {"ASSIGNED", "CORRECTIVE_ACTION"} or (order and order.status != "UNASSIGNED"):
            raise HTTPException(409, "This case has no assignable work order.")
        if worker not in {member.profile for member in eligible_staff(db, case, "worker")}:
            raise HTTPException(422, "Select an active worker in the authorized division.")
        if not order:
            order = WorkOrder(grievance=case.id, cycle=case.rejected)
            db.add(order)
        order.worker, order.status, order.instructions = worker, "ASSIGNED", note
        acknowledge(db, case, actor, correlation)
        record_progress(case, now())
        audit(db, case, actor, "WORK_ORDER_ASSIGNED", correlation, cycle=case.rejected)
        notice(db, case, worker, "A work order has been assigned to you.")
    elif action in {"start", "progress", "complete"}:
        check_role(actor, "worker")
        if not order or order.worker != actor.id:
            raise HTTPException(403, "Only the assigned worker can update this order.")
        if supervised(case) and not assigned_team_is_active(db, case, order):
            raise HTTPException(409, "The assigned team must be restored or replaced before work can continue.")
        if action == "start":
            if supervised(case) and not supervisor_photo(db, case, order, "SITE_BEFORE"):
                raise HTTPException(422, "The supervisor must save the GPS before photo before work starts.")
            transition(db, case, "IN_PROGRESS", actor, correlation)
            order.status = "IN_PROGRESS"
            record_progress(case, now())
            notify_citizen(db, case, "The assigned worker started work.")
        else:
            if case.status != "IN_PROGRESS" or not note:
                raise HTTPException(422, "An in-progress work order and a written update are required.")
            if action == "progress":
                record_progress(case, now())
                audit(db, case, actor, "WORK_PROGRESS", correlation, note=note)
                notify_citizen(db, case, "A worker posted a progress update.")
            elif supervised(case):
                order.status = "PENDING_VERIFICATION"
                record_progress(case, now())
                transition(db, case, "AWAITING_SUPERVISOR_VERIFICATION", actor, correlation, note=note)
                notice(db, case, order.supervisor, "The worker reported completion. Capture the after photo and verify the work.")
                notify_citizen(db, case, "Field work was reported complete and is awaiting a supervisor inspection.")
            else:
                photo = db.scalar(select(Evidence.id).where(
                    Evidence.grievance == case.id, Evidence.kind == "AFTER", Evidence.cycle == case.rejected,
                    Evidence.uploader == actor.id, Evidence.captured_at.is_not(None)
                ).limit(1))
                if case.policy.get("photo_required") and not case.hide_identity and not photo:
                    raise HTTPException(422, "Take a completion photograph with the in-app camera and precise location.")
                order.status, order.completed = "COMPLETED", now()
                case.last_progress_at, case.progress_due = order.completed, None
                transition(db, case, "WORK_COMPLETED", actor, correlation, note=note, evidence="photo" if photo else "written")
                transition(db, case, "AWAITING_CITIZEN_VERIFICATION", SYSTEM, correlation,
                           model="deterministic-policy", reason="Completion requires citizen verification.")
                notify_citizen(db, case, "Work is ready for your verification.")
    elif action in {"verify_work", "return_work"}:
        check_role(actor, "supervisor")
        if not supervised(case) or not order or order.supervisor != actor.id or not assigned_team_is_active(db, case, order):
            raise HTTPException(403, "Only the assigned active supervisor may verify this work.")
        if case.status != "AWAITING_SUPERVISOR_VERIFICATION" or not note:
            raise HTTPException(422, "A submitted work order and an inspection note are required.")
        if action == "return_work":
            audit(db, case, actor, "SUPERVISOR_RETURNED_WORK", correlation, note=note, cycle=case.rejected)
            corrective_work(db, case, actor, note, correlation)
        else:
            if not all(supervisor_photo(db, case, order, kind) for kind in ("SITE_BEFORE", "SITE_AFTER")):
                raise HTTPException(422, "Save both GPS photos for the current work cycle before verification.")
            order.status, order.completed = "COMPLETED", now()
            case.last_progress_at, case.progress_due = order.completed, None
            audit(db, case, actor, "SUPERVISOR_VERIFIED_WORK", correlation, note=note, cycle=case.rejected)
            transition(db, case, "WORK_COMPLETED", actor, correlation, note=note, evidence="supervisor GPS photos")
            transition(db, case, "AWAITING_CITIZEN_VERIFICATION", SYSTEM, correlation,
                       reason="The supervisor verified work. Citizen verification is next.")
            notify_citizen(db, case, "Your supervisor-verified work is ready for your review.")
    elif action in {"accept", "reject"}:
        check_role(actor, "citizen")
        if case.status != "AWAITING_CITIZEN_VERIFICATION":
            raise HTTPException(409, "This grievance is not awaiting your feedback.")
        if action == "reject" and not note:
            raise HTTPException(422, "Describe why the work is incomplete.")
        db.add(Feedback(grievance=case.id, cycle=case.rejected, decision=action, reason=note))
        if action == "accept":
            transition(db, case, "ACCEPTED", actor, correlation)
            if (case.policy.get("auto_close") and not case.sensitive and not case.hide_identity
                    and not db.scalar(open_reviews(case.id).where(CaseReview.kind == "APPEAL"))):
                transition(db, case, "CLOSED", SYSTEM, correlation, model="deterministic-policy",
                           reason="Citizen accepted and the category permits automatic closure.", policy=case.category)
                notify_citizen(db, case, "Your accepted grievance is closed.")
            else:
                notice(db, case, assigned_officer(db, case), "Citizen accepted work. Review closure eligibility.")
        else:
            transition(db, case, "DISPUTED", actor, correlation, note=note)
            corrective_work(db, case, actor, note, correlation)
    elif action == "close":
        check_role(actor, "officer", "supervisor")
        if not note:
            raise HTTPException(422, "Record your closure review decision.")
        if db.scalar(open_reviews(case.id).where(CaseReview.kind == "APPEAL")):
            raise HTTPException(409, "The independent appeal must be decided before closure.")
        transition(db, case, "CLOSED", actor, correlation, note=note, policy=case.category)
        notify_citizen(db, case, "Your accepted grievance was closed after officer review.")
    case.updated = now()


def summarize(db, case, actor=None):
    category = db.get(Category, case.category) if case.category else None
    department = db.get(Department, case.department) if case.department else None
    division = db.get(Division, case.division) if case.division else None
    risk = db.get(Risk, case.id)
    pending_review = db.scalar(open_reviews(case.id).with_only_columns(CaseReview.id).limit(1)) is not None
    return {
        "id": case.id, "reference": case.reference, "status": case.status, "location": case.location,
        "geography": [serialize_region(item) for item in region_path(db, case.region)
                      if item.kind != "hobli" or not case.hide_identity or not actor or actor.role == "citizen"]
        if case.region else [],
        "category": category.label if category else None, "department": department.name if department else None,
        "division": division.name if division else None, "created": iso(case.created), "updated": iso(case.updated),
        "deadline": iso(case.deadline), "risk": risk.level if risk else None, "rejections": case.rejected,
        "priority": case.priority, "pending_review": pending_review,
        "sensitive": case.sensitive, "identity_hidden": case.hide_identity,
    }


def detail(db, case, actor):
    protected = case.hide_identity and actor.role != "citizen"
    timeline = list(db.scalars(select(Audit).where(Audit.grievance == case.id).order_by(Audit.id)))
    order = active_order(db, case)
    risk = db.get(Risk, case.id)
    officer = db.get(Profile, case.officer) if assigned_officer(db, case) else None
    supervisor = db.get(Profile, order.supervisor) if order and order.supervisor else None
    worker = db.get(Profile, order.worker) if order and order.worker else None
    reviews = list(db.scalars(select(CaseReview).where(CaseReview.grievance == case.id).order_by(CaseReview.created.desc())))
    assignment_needs_staff = (supervised(case) and case.status in FIELD_STAGES
                              and not assigned_team_is_active(db, case, order))
    first_route = next((event for event in timeline if event.action in {"HUMAN_REVIEW_REQUIRED", "ASSIGNED"}), None)
    first_department = db.get(Department, first_route.details["department"]) if first_route and first_route.details.get("department") else None
    return {
        **summarize(db, case, actor), "description": None if protected else case.description,
        "department_id": case.department, "category_id": case.category,
        "first_route": {"queue": "Routing review" if first_route.action == "HUMAN_REVIEW_REQUIRED" else "Department queue",
                        "department": first_department.name if first_department else None,
                        "received_at": iso(first_route.created)} if first_route else None,
        "facts": {} if protected else case.facts, "language": case.language, "policy": case.policy,
        "incident": case.incident, "version": case.version, "risk_factors": risk.factors if risk else None,
        "priority_reason": "Priority reviewed by an authorized officer." if protected else case.priority_reason,
        "impact": case.impact, "responsible_officer": officer.name if officer else None,
        "supervised": supervised(case),
        "assignment_needs_staff": assignment_needs_staff,
        "original_deadline": iso(case.original_deadline), "acknowledgement_due": iso(case.acknowledgement_due),
        "acknowledged_at": iso(case.acknowledged_at), "progress_due": iso(case.progress_due),
        "last_progress_at": iso(case.last_progress_at),
        "reviews": [review_summary(row, actor, protected) for row in reviews],
        "work_order": {"cycle": order.cycle, "status": order.status, "worker": order.worker,
                       "supervisor": order.supervisor, "supervisor_name": supervisor.name if supervisor else None,
                       "worker_name": worker.name if worker else None,
                       "instructions": order.instructions if not protected or (
                           actor.role == "worker" and order.status != "UNASSIGNED"
                       ) else None} if order else None,
        "workers": [{"id": row.profile, "name": row.name} for row in eligible_staff(db, case, "worker")]
        if actor.role in {"officer", "supervisor", "admin"} and not supervised(case) else [],
        "timeline": [{"action": row.action, "role": row.role,
                      "actor": "AI_SYSTEM" if row.actor == "AI_SYSTEM" else row.role,
                      "details": {key: val for key, val in row.details.items()
                                  if key != "authority" and (not protected or key not in {"note", "history", "region", "previous"})},
                      "correlation": row.correlation, "created": iso(row.created)} for row in timeline],
        "evidence": [{"id": item.id, "kind": item.kind, "cycle": item.cycle, "created": iso(item.created),
                      "captured_at": iso(item.captured_at), "accuracy": item.accuracy}
                     for item in db.scalars(select(Evidence).where(Evidence.grievance == case.id).order_by(Evidence.created))
                     if not protected],
        "escalations": [{"trigger": item.trigger, "level": item.level, "created": iso(item.created),
                         "notified": bool(item.authority), "deadline": iso(item.deadline), "state": item.state,
                         "delivery": delivery_result(db, item)}
                        for item in db.scalars(select(Escalation).where(Escalation.grievance == case.id).order_by(Escalation.created))],
    }


def delivery_result(db, event):
    identifier = event.factors.get("notice")
    outbox = db.get(Outbox, identifier) if identifier else None
    return outbox.status if outbox else "NO_CONFIGURED_RECIPIENT"


def review_summary(row, actor, protected):
    assigned = row.reviewer == actor.id and actor.role in {"supervisor", "admin", *REGIONAL_AUTHORITIES}
    can_read_note = actor.role == "citizen" or assigned or (
        not protected and actor.role in {"supervisor", "admin", "officer"} and row.kind not in {"INACTION", "APPEAL"}
    )
    return {
        "id": row.id, "kind": row.kind, "cycle": row.cycle, "status": row.status, "level": row.level,
        "authority_name": AUTHORITY_NAMES[row.level],
        "created": iso(row.created), "due": iso(row.due), "acknowledged": iso(row.acknowledged),
        "decided": iso(row.decided), "assigned": bool(row.reviewer), "can_act": assigned and row.status != "DECIDED",
        "reason": row.reason if can_read_note else None, "decision": row.decision,
        "finding": row.finding if can_read_note else None,
        "response": row.response if can_read_note else None,
    }
