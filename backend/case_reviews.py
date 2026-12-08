from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, select

from .cases import (SYSTEM, active_order, audit, corrective_work, dispatch_work, eligible_staff, milestone_due, notice,
                    notify_citizen, open_reviews)
from .db import iso, now
from .department_flow import AUTHORITY_ROLES, PILOT_LEVELS
from .models import Audit, CaseReview, Feedback


def review_authorities(db, case, level):
    order = active_order(db, case)
    excluded = {case.officer, order.worker if order else None, order.supervisor if order else None}
    excluded.update(db.scalars(select(Audit.actor).where(
        Audit.grievance == case.id, Audit.action.in_(["WORK_COMPLETED", "CLOSED"])
    )))
    role = AUTHORITY_ROLES[level]
    return [member.profile for member in eligible_staff(db, case, role) if member.profile not in excluded]


def review_hours(case):
    return case.policy.get("review_hours", 24)


def later_levels(level):
    chain = (1, 2) if level < 3 else PILOT_LEVELS
    return chain[chain.index(level) + 1:]


def find_authority(db, case, levels, exclude=None):
    for level in levels:
        candidates = [item for item in review_authorities(db, case, level) if item != exclude]
        if candidates:
            return level, candidates[0]
    return None


def assign_authority(db, case, review, level, reviewer, when, correlation, note=None):
    previous_level = review.level if review.reviewer else None
    review.level = level
    review.reviewer = reviewer
    review.due = when + timedelta(hours=review_hours(case))
    review.acknowledged, review.status = None, "OPEN"
    notice(db, case, review.reviewer, "A higher-authority review is assigned to you.")
    audit(db, case, SYSTEM, "REVIEW_ROUTED", correlation, review=review.id, level=level,
          authority=review.reviewer, due=iso(review.due), previous_level=previous_level, note=note)
    case.updated = when


def create_review(db, case, kind, trigger, reason, when, correlation, exclude=None):
    existing = db.scalar(select(CaseReview).where(CaseReview.grievance == case.id, CaseReview.trigger == trigger))
    if existing:
        return existing
    level = PILOT_LEVELS[0] if case.policy.get("department_flow") else 1
    review = CaseReview(grievance=case.id, trigger=trigger, kind=kind, cycle=case.rejected,
                        reason=reason, created=when, due=when, level=level, status="OPEN")
    db.add(review)
    db.flush()
    target = find_authority(db, case, (level, *later_levels(level)), exclude) or (level, None)
    assign_authority(db, case, review, *target, when, correlation)
    notify_citizen(db, case, "Your grievance was sent for higher-authority review." if review.reviewer
                   else "A higher-authority review was recorded and is awaiting an eligible reviewer.")
    return review


def refer_to_department(db, case, actor, reason, correlation):
    if not case.policy.get("department_flow") or not case.department or case.status == "CLOSED":
        raise HTTPException(409, "Only an active case in one of the four department workflows can be referred.")
    trigger = f"OVERSIGHT_REFERRAL_{case.rejected}"
    existing = db.scalar(select(CaseReview.id).where(CaseReview.grievance == case.id, CaseReview.trigger == trigger))
    if not existing:
        review = create_review(db, case, "OVERSIGHT_REFERRAL", trigger, reason, now(), correlation, exclude=actor.id)
        audit(db, case, actor, "OVERSIGHT_REFERRED", correlation, review=review.id, note=reason)


def request_review(db, case, actor, kind, reason, correlation):
    appealable = {"AWAITING_CITIZEN_VERIFICATION", "CORRECTIVE_ACTION", "ACCEPTED", "CLOSED"}
    if kind == "APPEAL" and case.status not in appealable:
        raise HTTPException(409, "Appeals are available after a resolution response.")
    if kind == "INACTION" and case.status in {"ACCEPTED", "CLOSED"}:
        raise HTTPException(409, "Use the appeal option to review a resolution decision.")
    key = f"{kind}_{case.rejected}"
    existing = db.scalar(select(CaseReview).where(CaseReview.grievance == case.id, CaseReview.trigger == key))
    if existing:
        return
    review = create_review(db, case, kind, key, reason, now(), correlation)
    audit(db, case, actor, "CITIZEN_REVIEW_REQUESTED", correlation, review=review.id, kind=kind)


def assess_reviews(db, case, when, correlation):
    dispatch_work(db, case, correlation)
    pending = list(db.scalars(open_reviews(case.id)))
    for review in pending:
        if review.level >= 3 and review.kind != "APPEAL" and case.status in {"ACCEPTED", "CLOSED"}:
            review.status, review.decided, review.decision = "DECIDED", when, "work_verified"
            audit(db, case, SYSTEM, "OVERSIGHT_COMPLETED", correlation, review=review.id)
            case.updated = when
            continue
        authority = review_authorities(db, case, review.level)
        if review.reviewer not in authority:
            target = find_authority(db, case, (review.level, *later_levels(review.level)))
            if target or review.reviewer:
                assign_authority(db, case, review, *(target or (review.level, None)), when, correlation)
        elif when >= review.due and (review.kind == "APPEAL" or case.status != "AWAITING_CITIZEN_VERIFICATION"):
            target = find_authority(db, case, later_levels(review.level), exclude=review.reviewer)
            if target:
                assign_authority(db, case, review, *target, when, correlation)
                notify_citizen(db, case, "The review moved to the next authority after its response deadline.")
    if case.status in {"CLOSED", "ACCEPTED", "AWAITING_CITIZEN_VERIFICATION"}:
        return
    if not case.acknowledgement_due:
        case.acknowledgement_due = milestone_due(case, when, "acknowledgement_hours")
        order = active_order(db, case)
        if order and order.status in {"ASSIGNED", "IN_PROGRESS"}:
            case.acknowledged_at = order.created
            case.progress_due = milestone_due(case, when, "progress_hours")
        case.updated = when
    pending_kinds = {review.kind for review in pending}
    milestones = [
        ("MISSED_ACKNOWLEDGEMENT", case.acknowledgement_due if not case.acknowledged_at else None,
         "The responsible office missed the acknowledgement deadline."),
        ("STALLED_WORK", case.progress_due, "The case missed its next work update deadline."),
        ("MISSED_RESOLUTION", case.deadline, "The service target passed while work remained open."),
    ]
    for kind, due, reason in milestones:
        if due and when >= due and kind not in pending_kinds:
            create_review(db, case, kind, f"{kind}_{case.rejected}_{due.isoformat()}", reason, when, correlation)
    threshold = case.policy.get("rejection_threshold", 2)
    if case.rejected >= threshold:
        disputes = db.scalar(select(func.count()).select_from(Feedback).where(
            Feedback.grievance == case.id, Feedback.decision == "reject"
        ))
        if disputes >= threshold:
            create_review(db, case, "REPEATED_DISPUTES", f"REPEATED_DISPUTES_{disputes}",
                          "The citizen has repeatedly disputed the reported work.", when, correlation)


def act_on_review(db, case, actor, identifier, body, correlation):
    review = db.get(CaseReview, identifier, with_for_update=True)
    if not review or review.grievance != case.id:
        raise HTTPException(404, "Review not found.")
    if review.reviewer != actor.id or actor.id not in review_authorities(db, case, review.level):
        raise HTTPException(403, "Only the designated independent reviewer may act on this review.")
    if review.status == "DECIDED":
        raise HTTPException(409, "This review has already been decided.")
    if body.finding and (body.action == "acknowledge" or review.kind == "APPEAL"):
        raise HTTPException(422, "A service finding applies only to an operational review decision.")
    timestamp = now()
    if body.action == "escalate":
        target = find_authority(db, case, later_levels(review.level), exclude=actor.id)
        if not target:
            raise HTTPException(409, "There is no eligible higher authority configured for this case.")
        audit(db, case, actor, "REVIEW_FORWARDED", correlation, review=review.id, level=target[0], note=body.note)
        assign_authority(db, case, review, *target, timestamp, correlation)
        notify_citizen(db, case, "The reviewing officer forwarded your grievance to a higher authority.")
        return
    if not review.acknowledged:
        review.acknowledged, review.status = timestamp, "ACKNOWLEDGED"
        audit(db, case, actor, "REVIEW_ACKNOWLEDGED", correlation, review=review.id)
        notify_citizen(db, case, "The reviewing authority acknowledged your case.")
    if body.action != "acknowledge":
        if body.action == "corrective":
            corrective_work(db, case, actor, body.note, correlation)
        if body.action == "set_target":
            if not case.deadline or case.status not in {"ASSIGNED", "IN_PROGRESS", "CORRECTIVE_ACTION", "AWAITING_SUPERVISOR_VERIFICATION"}:
                raise HTTPException(409, "Assign the grievance to a service before revising its target.")
            previous = case.deadline
            case.deadline = timestamp + timedelta(hours=body.hours)
            audit(db, case, actor, "SERVICE_TARGET_REVISED", correlation, previous=iso(previous),
                  target=iso(case.deadline), note=body.note)
        ongoing = (review.level >= 3 and review.kind != "APPEAL"
                   and case.status not in {"ACCEPTED", "CLOSED", "AWAITING_CITIZEN_VERIFICATION"})
        if not ongoing:
            review.status, review.decided = "DECIDED", timestamp
        review.decision, review.response = body.action, body.note
        review.finding = body.finding
        audit(db, case, actor, "REVIEW_ACTION_RECORDED" if ongoing else "REVIEW_DECIDED", correlation,
              review=review.id, decision=body.action, note=body.note)
        notify_citizen(db, case, "The higher authority recorded a response to your review.")
    case.updated = timestamp
