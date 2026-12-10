from collections import defaultdict, deque
import asyncio
from dataclasses import asdict
import hmac
import json
import logging
from math import ceil
import re
from threading import Lock
from time import monotonic
from types import SimpleNamespace
from typing import Annotated, Literal
from uuid import uuid4

import httpx
from fastapi import Depends, FastAPI, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import and_, case as sql_case, func, or_, select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm.exc import StaleDataError

from starlette.concurrency import run_in_threadpool

from .accountability import assess, deliver, receive_simulation, webhook_signature
from .auth import COOKIE, DEMO_ACCOUNTS, actor_for, authenticate, check_role, digest, issue, legacy_demo_staff_email, login
from .case_reviews import act_on_review, assess_reviews, refer_to_department, request_review
from .cases import (SYSTEM, acknowledge, active_order, apply_route, assigned_team_is_active, audit, change_case, detail,
                    dispatch_work, eligible_staff, get_case,
                    get_draft, milestone_due, notice, notify_citizen, open_reviews, scope, set_priority, submit,
                    summarize, transition)
from .catalog import DEMO_ORG, FILES, load_pack
from .config import Settings
from .db import database, iso, now
from .department_flow import REGIONAL_AUTHORITIES, department_rank, supervised
from .evidence import EvidenceStore, MAX_UPLOAD, consume_capture, open_capture, sanitize
from .geography import demo_staff_email, region_path, route_for, serialize_region
from .intelligence import analyze_case, duplicate_features, incident_match, new_incident
from .intake import IntakePayload, catalog_query, jurisdiction, prepare, provider
from .models import (
    Audit, CaseReview, Category, Department, Division, Draft, Evidence, Feedback, Grievance, History, Jurisdiction, LoginSession, Membership,
    Notice, Organization, Profile, Region, RegionalRoute, Risk, Subdivision, WorkOrder,
)
from .observability import safe_trace_values

LOGGER = logging.getLogger("civicsetu.api")

class Credentials(BaseModel):
    email: str = Field(min_length=4, max_length=254)
    password: str = Field(min_length=8, max_length=220)


class CaseAction(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    action: Literal["acknowledge", "assign", "start", "progress", "complete", "verify_work", "return_work", "accept", "reject", "close"]
    note: str = Field(default="", max_length=2400)
    worker: str | None = Field(default=None, max_length=40)


class RouteReview(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    category: str = Field(max_length=80)
    note: str = Field(min_length=5, max_length=1200)
    officer: str | None = Field(default=None, max_length=40)


class PriorityReview(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    priority: int = Field(ge=0, le=3)
    note: str = Field(min_length=5, max_length=1200)


class CitizenReview(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    kind: Literal["APPEAL", "INACTION"]
    reason: str = Field(min_length=10, max_length=2400)


class OversightReferral(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    reason: str = Field(min_length=10, max_length=2400)


class ReviewAction(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    action: Literal["acknowledge", "corrective", "set_target", "record_decision", "escalate"]
    note: str = Field(default="", max_length=2400)
    hours: int | None = Field(default=None, ge=1, le=720)
    finding: Literal["inaction_confirmed", "action_documented", "service_blocked", "insufficient_evidence"] | None = None

    @model_validator(mode="after")
    def decision_requirements(self):
        if self.action != "acknowledge" and len(self.note) < 10:
            raise ValueError("Record the reason for your review decision.")
        if self.action == "set_target" and self.hours is None:
            raise ValueError("Enter the hours until the revised target.")
        return self


class IncidentAction(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    action: Literal["link", "unlink"]
    target: str | None = Field(default=None, max_length=32)


class StaffChange(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    email: str = Field(min_length=4, max_length=254)
    department: str | None = Field(default=None, max_length=64)
    division: str | None = Field(default=None, max_length=80)
    region: str | None = Field(default=None, max_length=32)
    supervisor_email: str | None = Field(default=None, min_length=4, max_length=254)
    role: Literal["officer", "supervisor", "worker", "department_head", "district_authority", "state_authority"]
    active: bool = True
    sensitive: bool = False


class EscalationChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reminder_fraction: float = Field(gt=0, lt=1)
    risk_fraction: float = Field(gt=0, lt=1)
    level_2_hours: int = Field(ge=1, le=720)
    level_3_hours: int = Field(ge=2, le=1440)
    rejection_threshold: int = Field(ge=2, le=20)
    verification_hours: int = Field(ge=1, le=168)
    acknowledgement_hours: int = Field(default=24, ge=1, le=168)
    progress_hours: int = Field(default=48, ge=1, le=168)
    review_hours: int = Field(default=24, ge=1, le=168)
    sla_hours: int | None = Field(default=None, ge=1, le=8760)
    photo_required: bool | None = None


class RouteChange(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    department: str = Field(min_length=1, max_length=64)
    region: str = Field(min_length=1, max_length=32)
    division: str = Field(min_length=1, max_length=80)
    active: bool = True


class DivisionCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    department: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=2, max_length=120)


def create_app(settings: Settings | None = None):
    cfg = settings or Settings.from_env()
    if cfg.demo and not cfg.database.startswith("sqlite:"):
        raise RuntimeError("Simulated accounts require a dedicated SQLite demo database.")
    _, sessions = database(cfg.database)
    storage = EvidenceStore(cfg)
    web = FastAPI(title="CivicSetu AI", version="0.1", docs_url="/api/docs" if cfg.demo else None,
                  openapi_url="/api/openapi.json" if cfg.demo else None, redoc_url=None)
    web.state.sessions = sessions
    login_limits = {}
    login_lock = Lock()

    def db_session():
        with sessions() as db:
            yield db

    def current(request: Request, db=Depends(db_session)):
        return authenticate(db, request)

    def login_limit(request: Request):
        host = request.client.host if request.client else "unknown"
        stamp = monotonic()
        with login_lock:
            expired = [key for key, values in login_limits.items() if stamp - values[-1] > 60]
            for key in expired:
                del login_limits[key]
            if len(login_limits) >= 5000 and host not in login_limits:
                raise HTTPException(429, "Too many sign-in attempts. Try again in a minute.", headers={"Retry-After": "60"})
            attempts = login_limits.setdefault(host, deque(maxlen=20))
            if len(attempts) >= 20 and stamp - attempts[0] <= 60:
                wait = max(1, ceil(60 - (stamp - attempts[0])))
                raise HTTPException(429, f"Too many sign-in attempts. Try again in {wait} seconds.", headers={"Retry-After": str(wait)})
            attempts.append(stamp)

    def org_for(db, actor, requested=None):
        if requested and actor.org and requested != actor.org:
            raise HTTPException(404, "Organization not found.")
        identifier = requested or actor.org or (DEMO_ORG if cfg.demo else None)
        org = db.get(Organization, identifier) if identifier else db.scalar(select(Organization).order_by(Organization.name).limit(1))
        if not org:
            raise HTTPException(503, "No grievance directory has been configured.")
        return org

    @web.middleware("http")
    async def request_policy(request: Request, call_next):
        request.state.correlation = uuid4().hex
        webhook = request.url.path == "/api/webhooks/mock"
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            if not webhook and request.headers.get("X-CivicSetu-Request") != "1":
                return JSONResponse({"detail": "A same-origin application request is required."}, status_code=403)
            size = request.headers.get("content-length", "0")
            if not size.isdecimal() or int(size) > 13 * 1024 * 1024:
                return JSONResponse({"detail": "Request exceeds the upload limit."}, status_code=413)
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = request.state.correlation
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @web.exception_handler(RequestValidationError)
    async def invalid_request(_request, _error):
        return JSONResponse({"detail": "Check the required fields and their allowed lengths."}, status_code=422)

    async def concurrent_write(_request, _error):
        return JSONResponse({"detail": "The record changed during this request. Refresh and try again."}, status_code=409)

    web.add_exception_handler(IntegrityError, concurrent_write)
    web.add_exception_handler(StaleDataError, concurrent_write)

    @web.exception_handler(OperationalError)
    async def database_failure(_request, _error):
        return JSONResponse({"detail": "The database is temporarily unavailable."}, status_code=503)

    @web.get("/api/health")
    def health(db=Depends(db_session)):
        db.execute(text("SELECT 1 FROM organizations LIMIT 1"))
        return {"status": "ready", "demo": cfg.demo}

    @web.get("/api/config")
    def public_config():
        return {"demo": cfg.demo, "speech": bool(cfg.ai_url and cfg.speech_model)}

    @web.get("/api/regions")
    def regions(parent: str | None = None, db=Depends(db_session)):
        rows = list(db.scalars(
            select(Region).where(Region.parent == parent).order_by(func.lower(Region.name), Region.id)
        ))
        parents = set(db.scalars(select(Region.parent).where(Region.parent.in_([item.id for item in rows])).distinct()))
        return [serialize_region(item, item.id in parents) for item in rows]

    @web.get("/api/demo/departments")
    def demo_departments(db=Depends(db_session)):
        if not cfg.demo:
            raise HTTPException(404, "Simulation is unavailable.")
        return [dict(row._mapping) | {"pilot_order": department_rank(row.id)} for row in db.execute(
            select(Department.id, Department.name).where(Department.org == DEMO_ORG).order_by(Department.name)
        )]

    def begin_session(request, response, db, profile):
        previous = request.cookies.get(COOKIE)
        if previous and (old := db.get(LoginSession, digest(previous))):
            db.delete(old)
        issue(db, response, profile, cfg)
        db.commit()
        return asdict(actor_for(db, profile))

    @web.post("/api/auth/login")
    def password_login(body: Credentials, request: Request, response: Response, db=Depends(db_session)):
        login_limit(request)
        return begin_session(request, response, db, login(db, cfg, body.email.strip(), body.password))

    @web.post("/api/auth/demo/{account}")
    def demo_login(account: str, request: Request, response: Response, db=Depends(db_session)):
        if not cfg.demo or account not in DEMO_ACCOUNTS:
            raise HTTPException(404, "Account not found.")
        login_limit(request)
        profile = db.scalar(select(Profile).where(Profile.email == DEMO_ACCOUNTS[account][0], Profile.active.is_(True)))
        if not profile:
            raise HTTPException(503, "Provision the simulation accounts first.")
        return begin_session(request, response, db, profile)

    @web.post("/api/auth/demo/region/{state}/{department}/{role}")
    def regional_login(state: str, department: str, role: Literal["officer", "worker", "supervisor", "department_head"], request: Request,
                       response: Response, db=Depends(db_session)):
        if not cfg.demo:
            raise HTTPException(404, "Account not found.")
        login_limit(request)
        scope_filter = Membership.region == state if role == "department_head" else Membership.division == f"{department}-{state}"
        profile = db.scalar(select(Profile).join(Membership, Membership.profile == Profile.id).where(
            Profile.email == demo_staff_email(state, department, role), Profile.active.is_(True),
            Membership.org == DEMO_ORG, Membership.active.is_(True), Membership.role == role,
            Membership.department == department, scope_filter,
        ))
        if not profile:
            raise HTTPException(404, "This simulated workspace is unavailable.")
        return begin_session(request, response, db, profile)

    @web.post("/api/auth/demo/oversight/{region}/{role}")
    def demo_oversight_login(region: str, role: Literal["district_authority", "state_authority"], request: Request,
                             response: Response, db=Depends(db_session)):
        if not cfg.demo:
            raise HTTPException(404, "Account not found.")
        login_limit(request)
        profile = db.scalar(select(Profile).join(Membership, Membership.profile == Profile.id).where(
            Profile.email == demo_staff_email(region, "oversight", role), Profile.active.is_(True),
            Membership.org == DEMO_ORG, Membership.active.is_(True), Membership.role == role, Membership.region == region,
        ))
        if not profile:
            raise HTTPException(404, "This simulated authority workspace is unavailable.")
        return begin_session(request, response, db, profile)

    @web.post("/api/auth/demo/legacy/{department}/{role}")
    def legacy_login(department: str, role: Literal["officer", "worker", "supervisor"], request: Request,
                     response: Response, db=Depends(db_session)):
        if not cfg.demo:
            raise HTTPException(404, "Account not found.")
        login_limit(request)
        division = Membership.division == f"{department}-DIV"
        if role == "supervisor":
            division = or_(division, Membership.division.is_(None))
        profile = db.scalar(select(Profile).join(Membership, Membership.profile == Profile.id).where(
            Profile.email == legacy_demo_staff_email(department, role), Profile.active.is_(True),
            Membership.org == DEMO_ORG, Membership.active.is_(True), Membership.role == role,
            Membership.department == department, division,
        ))
        if not profile:
            raise HTTPException(404, "This legacy demo workspace is unavailable.")
        return begin_session(request, response, db, profile)

    @web.post("/api/auth/logout")
    def logout(request: Request, response: Response, db=Depends(db_session)):
        token = request.cookies.get(COOKIE)
        if token and (record := db.get(LoginSession, digest(token))):
            db.delete(record)
            db.commit()
        response.delete_cookie(COOKIE, httponly=True, secure=cfg.secure_cookie, samesite="lax")
        return {"signed_out": True}

    @web.get("/api/me")
    def me(actor=Depends(current)):
        return asdict(actor)

    @web.get("/api/catalog")
    def catalog(organization: str | None = None, db=Depends(db_session), actor=Depends(current)):
        org = org_for(db, actor, organization)
        categories, locations = catalog_query(db, org.id)
        departments = db.execute(select(Department.id, Department.name).where(
            Department.org == org.id, *([Department.id == actor.department] if actor.department else [])
        ).order_by(Department.name)).all()
        department_ids = [row.id for row in departments]
        issue_counts = defaultdict(list)
        if department_ids:
            volume = func.count(History.id)
            for department, issue, count in db.execute(select(Category.department, Category.label, volume).outerjoin(
                History, History.category == Category.id
            ).where(Category.department.in_(department_ids)).group_by(Category.department, Category.id, Category.label)
                .order_by(Category.department, volume.desc(), Category.label)):
                if len(issue_counts[department]) < 3:
                    issue_counts[department].append({"label": issue.split(" · ", 1)[-1], "count": count})
        division = db.get(Division, actor.division) if actor.division else None
        area = db.get(Region, actor.region) if actor.region else None
        has_regions = bool(db.scalar(select(Region.id).limit(1)))
        division_has_regions = not division or bool(db.scalar(select(RegionalRoute.region).where(
            RegionalRoute.division == division.id
        ).limit(1))) or bool(db.scalar(select(Grievance.id).where(
            Grievance.division == division.id, Grievance.region.is_not(None)
        ).limit(1)))
        return {"org": org.id, "name": org.name, "provenance": org.provenance, "locations": locations,
                "regional": has_regions, "can_filter_region": has_regions and division_has_regions,
                "departments": [dict(row._mapping) | {"pilot_order": department_rank(row.id), "common_issues": issue_counts[row.id]}
                                for row in departments],
                "workspace_division": division.name if division else area.name if area else None,
                "categories": [{"id": item.id, "label": item.label, "department": item.department} for item in categories]}

    @web.post("/api/drafts")
    def create_draft(body: IntakePayload, request: Request, organization: str | None = None,
                     db=Depends(db_session), actor=Depends(current)):
        check_role(actor, "citizen")
        org = org_for(db, actor, organization)
        fields = prepare(db, org.id, body, cfg)
        draft = Draft(citizen=actor.id, org=org.id, fields=fields)
        db.add(draft)
        audit(db, None, SYSTEM, "INTAKE_PREVIEW", request.state.correlation, model=fields["model"],
              confidence=fields["confidence"], policy=fields["category"], outcome="ready" if fields["ready"] else "questions")
        db.commit()
        return {"id": draft.id, "version": draft.version, "fields": fields}

    @web.get("/api/drafts")
    def drafts(db=Depends(db_session), actor=Depends(current)):
        check_role(actor, "citizen")
        records = db.scalars(select(Draft).where(Draft.citizen == actor.id, Draft.grievance.is_(None))
                             .order_by(Draft.created.desc()).limit(10))
        return [{"id": item.id, "version": item.version, "fields": item.fields} for item in records]

    @web.patch("/api/drafts/{identifier}")
    def revise_draft(identifier: str, body: IntakePayload, request: Request, db=Depends(db_session), actor=Depends(current)):
        draft = get_draft(db, actor, identifier, lock=True)
        if draft.grievance:
            raise HTTPException(409, "This draft has already been submitted.")
        draft.fields = prepare(db, draft.org, body, cfg)
        audit(db, None, SYSTEM, "INTAKE_REVIEWED", request.state.correlation, model=draft.fields["model"],
              confidence=draft.fields["confidence"], policy=draft.fields["category"],
              outcome="ready" if draft.fields["ready"] else "questions")
        db.commit()
        return {"id": draft.id, "version": draft.version, "fields": draft.fields}

    def save_evidence(db, case, actor, kind, image, capture, correlation):
        if not image:
            db.commit()
            return
        address = None
        try:
            address = storage.record(db, case, actor, kind, image, capture, correlation)
            db.commit()
        except Exception:
            db.rollback()
            if address:
                try:
                    storage.remove(address)
                except (OSError, HTTPException):
                    LOGGER.error("Evidence object cleanup failed")
            raise

    @web.post("/api/drafts/{identifier}/capture")
    def draft_capture(identifier: str, version: Annotated[int, Form()], db=Depends(db_session), actor=Depends(current)):
        draft = get_draft(db, actor, identifier, lock=True)
        if draft.grievance or draft.version != version or not draft.fields["ready"]:
            raise HTTPException(409, "Review the latest complaint details before taking a photograph.")
        return open_capture(db, actor, draft.id, "DRAFT_BEFORE", draft.version)

    @web.post("/api/drafts/{identifier}/confirm")
    def confirm(identifier: str, request: Request, confirmed: Annotated[bool, Form()], version: Annotated[int, Form()],
                capture: Annotated[str | None, Form()] = None, photo: UploadFile | None = None,
                db=Depends(db_session), actor=Depends(current)):
        draft = get_draft(db, actor, identifier, lock=True)
        if not confirmed:
            raise HTTPException(422, "Confirm your complaint before submitting it.")
        if draft.grievance:
            return summarize(db, db.get(Grievance, draft.grievance))
        if draft.version != version:
            raise HTTPException(409, "Review the latest draft before confirming.")
        category = db.get(Category, draft.fields["category"]) if draft.fields["category"] else None
        if category and any(not draft.fields["answers"].get(name) for name in category.required):
            raise HTTPException(409, "The category requirements changed. Review your draft again.")
        mapping = jurisdiction(db, category, draft.fields["location"], draft.fields.get("region")) if category else None
        if capture and not photo:
            raise HTTPException(422, "A photograph is required with camera capture data.")
        location = consume_capture(db, actor, draft.id, "DRAFT_BEFORE", version, capture) if photo else None
        image = sanitize(photo) if photo else None
        try:
            case, created = submit(db, actor, draft, category, mapping, request.state.correlation)
            if created:
                analyze_case(db, case, category, cfg, request.state.correlation)
            save_evidence(db, case, actor, "BEFORE", image, location, request.state.correlation)
        except (IntegrityError, StaleDataError):
            db.rollback()
            existing = get_draft(db, actor, identifier)
            if not existing.grievance:
                raise
            case = db.get(Grievance, existing.grievance)
        return summarize(db, case)

    def queue_filters(db, actor, department, region):
        filters = [scope(actor)]
        if department:
            filters.append(Grievance.department.is_(None) if department == "unassigned" else Grievance.department == department)
        if region:
            area = region_path(db, region)[-1]
            filters.append(select(Region.id).where(
                Region.id == Grievance.region, Region.path.startswith(area.path, autoescape=True)
            ).exists())
            if area.kind == "hobli" and actor.role != "citizen":
                filters.append(Grievance.hide_identity.is_(False))
        return filters

    @web.get("/api/cases")
    def cases(search: str = "", status: str = "", risk: str = "", department: str = "", region: str = "",
              priority: Annotated[int | None, Query(ge=0, le=3)] = None, pending_review: bool = False,
              offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 100,
              db=Depends(db_session), actor=Depends(current)):
        query = select(Grievance).where(*queue_filters(db, actor, department, region))
        if search:
            query = query.where(or_(Grievance.reference.icontains(search[:120], autoescape=True),
                                   Grievance.location.icontains(search[:120], autoescape=True)))
        if status:
            query = query.where(Grievance.status == status)
        if risk:
            query = query.join(Risk, Risk.grievance == Grievance.id).where(Risk.level == risk)
        if priority is not None:
            query = query.where(Grievance.priority == priority)
        if pending_review:
            condition = open_reviews(Grievance.id)
            if actor.role in {"supervisor", "admin", *REGIONAL_AUTHORITIES}:
                condition = condition.where(CaseReview.reviewer == actor.id)
            query = query.where(condition.exists())
        if actor.role == "citizen":
            query = query.order_by(Grievance.updated.desc(), Grievance.id)
        else:
            acknowledgement = sql_case((Grievance.acknowledged_at.is_(None), Grievance.acknowledgement_due))
            due = func.coalesce(Grievance.progress_due, acknowledgement, Grievance.deadline)
            query = query.order_by(Grievance.status == "CLOSED", Grievance.priority, due.asc().nulls_last(),
                                   Grievance.created, Grievance.id)
        return [summarize(db, record, actor) for record in db.scalars(query.offset(offset).limit(limit))]

    @web.get("/api/cases/{identifier}")
    def case_detail(identifier: str, db=Depends(db_session), actor=Depends(current)):
        return detail(db, get_case(db, actor, identifier), actor)

    @web.get("/api/metrics")
    def metrics(department: str = "", region: str = "", db=Depends(db_session), actor=Depends(current)):
        attention = Grievance.status == "AWAITING_CITIZEN_VERIFICATION" if actor.role == "citizen" else or_(
            Grievance.status.in_(["HUMAN_REVIEW_REQUIRED", "CORRECTIVE_ACTION", "AWAITING_SUPERVISOR_VERIFICATION"]),
            Risk.level == "AT_RISK", open_reviews(Grievance.id).exists(),
        )
        totals = db.execute(select(
            func.count().label("total"),
            func.sum(sql_case((Grievance.status != "CLOSED", 1), else_=0)).label("active"),
            func.sum(sql_case((Grievance.status == "CLOSED", 1), else_=0)).label("closed"),
            func.sum(sql_case((attention, 1), else_=0)).label("attention"),
            func.sum(sql_case((Risk.level == "BREACHED", 1), else_=0)).label("breached"),
        ).select_from(Grievance).outerjoin(Risk, Risk.grievance == Grievance.id)
          .where(*queue_filters(db, actor, department, region))).one()
        return {name: value or 0 for name, value in totals._mapping.items()}

    @web.get("/api/workload")
    def workload(department: str = "", region: str = "", db=Depends(db_session), actor=Depends(current)):
        check_role(actor, "supervisor", "admin", *REGIONAL_AUTHORITIES)
        disputes = select(func.count()).select_from(Feedback).where(
            Feedback.grievance == Grievance.id, Feedback.decision == "reject"
        ).correlate(Grievance).scalar_subquery()
        rows = db.execute(select(
            Department.name.label("department"),
            Division.name.label("division"),
            func.count().label("active"),
            func.sum(sql_case((Risk.level == "AT_RISK", 1), else_=0)).label("at_risk"),
            func.sum(sql_case((Risk.level == "BREACHED", 1), else_=0)).label("overdue"),
            func.sum(sql_case((disputes >= 2, 1), else_=0)).label("repeated_disputes"),
        ).select_from(Grievance).outerjoin(Department, Department.id == Grievance.department)
          .outerjoin(Division, Division.id == Grievance.division)
          .outerjoin(Risk, Risk.grievance == Grievance.id)
          .where(*queue_filters(db, actor, department, region), Grievance.status != "CLOSED")
          .group_by(Department.name, Division.name).order_by(Department.name, Division.name)).all()
        return [dict(row._mapping) for row in rows]

    @web.post("/api/cases/{identifier}/actions")
    def update_case(identifier: str, body: CaseAction, request: Request, db=Depends(db_session), actor=Depends(current)):
        case = get_case(db, actor, identifier, lock=True)
        change_case(db, actor, case, body.action, request.state.correlation, body.note, body.worker)
        if body.action == "reject":
            assess_reviews(db, case, now(), request.state.correlation)
        db.commit()
        return detail(db, case, actor)

    @web.post("/api/cases/{identifier}/priority")
    def review_priority(identifier: str, body: PriorityReview, request: Request,
                        db=Depends(db_session), actor=Depends(current)):
        check_role(actor, "officer", "supervisor", "admin")
        case = get_case(db, actor, identifier, lock=True)
        set_priority(db, case, actor, body.priority, body.note, request.state.correlation)
        db.commit()
        return detail(db, case, actor)

    @web.post("/api/cases/{identifier}/higher-review")
    def citizen_review(identifier: str, body: CitizenReview, request: Request,
                       db=Depends(db_session), actor=Depends(current)):
        check_role(actor, "citizen")
        case = get_case(db, actor, identifier, lock=True)
        request_review(db, case, actor, body.kind, body.reason, request.state.correlation)
        db.commit()
        return detail(db, case, actor)

    @web.post("/api/cases/{identifier}/higher-review/{review_id}")
    def decide_review(identifier: str, review_id: str, body: ReviewAction, request: Request,
                      db=Depends(db_session), actor=Depends(current)):
        check_role(actor, "supervisor", "admin", *REGIONAL_AUTHORITIES)
        case = get_case(db, actor, identifier, lock=True)
        act_on_review(db, case, actor, review_id, body, request.state.correlation)
        db.commit()
        return detail(db, case, actor)

    @web.post("/api/cases/{identifier}/department-referral")
    def department_referral(identifier: str, body: OversightReferral, request: Request,
                            db=Depends(db_session), actor=Depends(current)):
        check_role(actor, "state_authority", "admin")
        case = get_case(db, actor, identifier, lock=True)
        refer_to_department(db, case, actor, body.reason, request.state.correlation)
        db.commit()
        return detail(db, case, actor)

    @web.get("/api/cases/{identifier}/routing-officers")
    def routing_officers(identifier: str, category: str, transfer: bool = False, readiness: bool = False,
                         db=Depends(db_session), actor=Depends(current)):
        if transfer:
            check_role(actor, "admin")
        else:
            check_role(actor, "officer", "supervisor", "admin")
        case = get_case(db, actor, identifier)
        service = db.get(Category, category)
        if not service or service.org != case.org or (not transfer and case.department and service.department != case.department):
            raise HTTPException(422, "Choose a service in the permitted department.")
        mapping = jurisdiction(db, service, case.location, case.region)
        if not mapping or (actor.division and actor.division != mapping.division):
            return {"officers": [], "blocked": "This service has no authorized receiving division for the incident."} if readiness else []
        if readiness and not transfer and case.sensitive and case.category and not service.sensitive:
            return {"officers": [], "blocked": "Choose a sensitive category. This case requires protected handling."}
        if readiness and transfer and (mapping.department, mapping.division) == (case.department, case.division):
            return {"officers": [], "blocked": "Choose a different department or receiving division."}
        target = SimpleNamespace(org=case.org, department=mapping.department, division=mapping.division,
                                 sensitive=service.sensitive or bool(transfer and case.category and case.sensitive),
                                 hide_identity=service.hide_identity or bool(transfer and case.category and case.hide_identity))
        officers = [{"id": row.profile, "name": row.name} for row in eligible_staff(db, target, "officer")]
        if not readiness:
            return officers
        auto_team = bool(case.region and department_rank(mapping.department) is not None
                         and not target.sensitive and not target.hide_identity)
        blocked = None if officers or auto_team else "Ask an admin to add an eligible officer for this division."
        return {"officers": officers, "blocked": blocked}

    @web.post("/api/cases/{identifier}/transfer")
    def transfer(identifier: str, body: RouteReview, request: Request, db=Depends(db_session), actor=Depends(current)):
        check_role(actor, "admin")
        case = get_case(db, actor, identifier, lock=True)
        order = active_order(db, case)
        if case.status not in {"HUMAN_REVIEW_REQUIRED", "ASSIGNED", "CORRECTIVE_ACTION"} or (
            order and order.status not in {"UNASSIGNED", "ASSIGNED"}
        ):
            raise HTTPException(409, "The grievance can be transferred before a worker starts the active order.")
        category = db.get(Category, body.category)
        if not category or category.org != case.org:
            raise HTTPException(422, "Choose a service in your organization.")
        mapping = jurisdiction(db, category, case.location, case.region)
        if not mapping or (mapping.department, mapping.division) == (case.department, case.division):
            raise HTTPException(422, "Choose a different department or division that covers the incident.")
        prior = {"department": case.department, "division": case.division, "category": case.category,
                 "officer": case.officer, "incident": case.incident, "acknowledgement_due": iso(case.acknowledgement_due),
                 "acknowledged_at": iso(case.acknowledged_at)}
        sensitive, protected = case.sensitive and bool(case.category), case.hide_identity and bool(case.category)
        apply_route(db, case, category, mapping)
        case.sensitive, case.hide_identity = sensitive or case.sensitive, protected or case.hide_identity
        officers = [member.profile for member in eligible_staff(db, case, "officer")]
        case.officer = body.officer or (officers[0] if len(officers) == 1 else None)
        if case.officer not in officers and (body.officer or not supervised(case)):
            raise HTTPException(422, "Select an active authorized officer for the receiving division.")
        if order and order.worker:
            audit(db, case, actor, "WORK_ASSIGNMENT_WITHDRAWN", request.state.correlation,
                  worker=order.worker, cycle=case.rejected)
            notice(db, case, order.worker, "This work order moved to another division.")
            if order.supervisor:
                notice(db, case, order.supervisor, "This work order moved to another division.")
                order.status = "SUPERSEDED"
                case.rejected += 1
                db.add(WorkOrder(grievance=case.id, cycle=case.rejected, instructions=body.note))
            else:
                order.status, order.worker = "UNASSIGNED", None
        case.incident = None
        timestamp = now()
        case.updated = timestamp
        case.acknowledgement_due = milestone_due(case, timestamp, "acknowledgement_hours")
        case.acknowledged_at, case.progress_due = None, None
        if case.status == "HUMAN_REVIEW_REQUIRED":
            transition(db, case, "ASSIGNED", actor, request.state.correlation, note=body.note)
        audit(db, case, actor, "DEPARTMENT_TRANSFERRED", request.state.correlation,
              previous=prior, department=case.department, division=case.division, note=body.note)
        notice(db, case, case.officer, "A grievance was transferred to your division. Acknowledge ownership.")
        notify_citizen(db, case, "Your grievance was transferred to the service responsible for the incident.")
        dispatch_work(db, case, request.state.correlation)
        db.commit()
        return detail(db, case, actor)

    @web.post("/api/cases/{identifier}/review")
    def review(identifier: str, body: RouteReview, request: Request, db=Depends(db_session), actor=Depends(current)):
        check_role(actor, "officer", "supervisor", "admin")
        case = get_case(db, actor, identifier, lock=True)
        if case.status != "HUMAN_REVIEW_REQUIRED":
            raise HTTPException(409, "This grievance is not awaiting routing review.")
        category = db.get(Category, body.category)
        if not category or category.org != case.org or (case.department and category.department != case.department):
            raise HTTPException(422, "Choose a category within the permitted routing scope.")
        if case.sensitive and case.category and not category.sensitive:
            raise HTTPException(422, "A sensitive case cannot be downgraded through routine routing review.")
        mapping = jurisdiction(db, category, case.location, case.region)
        if not mapping:
            raise HTTPException(422, "The selected department does not cover the incident location.")
        if actor.division and actor.role in {"officer", "supervisor"} and mapping.division != actor.division:
            raise HTTPException(403, "The reviewed route must remain in your division.")
        apply_route(db, case, category, mapping)
        authorized = {row.profile for row in eligible_staff(db, case, "officer")}
        if body.officer and body.officer not in authorized:
            raise HTTPException(422, "Select an authorized division officer.")
        case.officer = body.officer or case.officer or (actor.id if actor.id in authorized else None)
        if not case.officer and not supervised(case):
            raise HTTPException(422, "This division needs an active authorized officer.")
        transition(db, case, "ASSIGNED", actor, request.state.correlation, note=body.note, policy=case.category)
        analyze_case(db, case, category, cfg, request.state.correlation)
        notice(db, case, case.officer, "Grievance assigned after authorized review.")
        dispatch_work(db, case, request.state.correlation)
        db.commit()
        return detail(db, case, actor)

    @web.post("/api/cases/{identifier}/incident")
    def incident(identifier: str, body: IncidentAction, request: Request, db=Depends(db_session), actor=Depends(current)):
        check_role(actor, "officer", "supervisor")
        case = get_case(db, actor, identifier, lock=True)
        if case.sensitive or case.hide_identity or not case.category:
            raise HTTPException(403, "This grievance is excluded from shared incidents.")
        if body.action == "unlink":
            if not case.incident:
                raise HTTPException(409, "This grievance is not linked to an incident.")
            previous = case.incident
            case.incident = new_incident(db, case)
            audit(db, case, actor, "INCIDENT_UNLINKED", request.state.correlation, previous=previous, incident=case.incident)
        else:
            target = get_case(db, actor, body.target or "")
            if target.id == case.id or target.sensitive or target.hide_identity or not target.incident:
                raise HTTPException(422, "Select another eligible grievance in your scope.")
            category = db.get(Category, case.category)
            factors = duplicate_features(category, case, target)
            if not incident_match(factors) or target.status == "CLOSED":
                raise HTTPException(422, "The category, location, timing or description does not support this link.")
            if case.incident == target.incident:
                return detail(db, case, actor)
            case.incident = target.incident
            audit(db, case, actor, "INCIDENT_LINKED", request.state.correlation, match=factors, incident=case.incident)
        case.updated = now()
        db.commit()
        return detail(db, case, actor)

    def evidence_target(db, actor, identifier, kind):
        case = get_case(db, actor, identifier, lock=True)
        if kind in {"SITE_BEFORE", "SITE_AFTER"}:
            order = active_order(db, case)
            if (actor.role != "supervisor" or not supervised(case) or not order or order.supervisor != actor.id
                    or not assigned_team_is_active(db, case, order)):
                raise HTTPException(403, "Only the assigned supervisor may add site evidence.")
            allowed = {"ASSIGNED", "CORRECTIVE_ACTION"} if kind == "SITE_BEFORE" else {"AWAITING_SUPERVISOR_VERIFICATION"}
            if case.status not in allowed:
                raise HTTPException(409, "This site photo cannot be added at the current stage.")
        elif kind == "AFTER":
            order = active_order(db, case)
            if (actor.role != "worker" or supervised(case) or not order
                    or order.worker != actor.id or case.status != "IN_PROGRESS"):
                raise HTTPException(403, "Only the current worker can add active completion evidence.")
            if case.hide_identity:
                raise HTTPException(422, "Submit written completion evidence for this protected case.")
        else:
            check_role(actor, "citizen")
            allowed = {"ASSIGNED", "HUMAN_REVIEW_REQUIRED", "IN_PROGRESS"} if kind == "BEFORE" else {
                "AWAITING_CITIZEN_VERIFICATION", "CORRECTIVE_ACTION"}
            if case.status not in allowed:
                raise HTTPException(409, "This evidence type cannot be added at the current stage.")
        return case

    @web.post("/api/cases/{identifier}/evidence/{kind}/capture")
    def case_capture(identifier: str, kind: Literal["BEFORE", "AFTER", "DISPUTE", "SITE_BEFORE", "SITE_AFTER"],
                     db=Depends(db_session), actor=Depends(current)):
        case = evidence_target(db, actor, identifier, kind)
        return open_capture(db, actor, case.id, kind, case.rejected)

    @web.post("/api/cases/{identifier}/evidence/{kind}")
    def upload_evidence(identifier: str, kind: Literal["BEFORE", "AFTER", "DISPUTE", "SITE_BEFORE", "SITE_AFTER"], photo: UploadFile, request: Request,
                        capture: Annotated[str | None, Form()] = None, db=Depends(db_session), actor=Depends(current)):
        case = evidence_target(db, actor, identifier, kind)
        location = consume_capture(db, actor, case.id, kind, case.rejected, capture)
        image = sanitize(photo)
        if kind == "SITE_BEFORE":
            was_acknowledged = case.acknowledged_at
            acknowledge(db, case, actor, request.state.correlation)
            if not was_acknowledged or not db.scalar(select(Evidence.id).where(
                Evidence.grievance == case.id, Evidence.kind == kind, Evidence.cycle == case.rejected,
            ).limit(1)):
                notice(db, case, active_order(db, case).worker, "Your supervisor saved the before photo. You can start work.")
        save_evidence(db, case, actor, kind, image, location, request.state.correlation)
        return detail(db, case, actor)

    @web.get("/api/cases/{identifier}/evidence/{evidence_id}")
    def read_evidence(identifier: str, evidence_id: str, db=Depends(db_session), actor=Depends(current)):
        case = get_case(db, actor, identifier)
        item = db.get(Evidence, evidence_id)
        if not item or item.grievance != case.id or (case.hide_identity and actor.role != "citizen"):
            raise HTTPException(404, "Evidence not found.")
        return Response(storage.read(storage.address(case, evidence_id)), media_type=item.content_type)

    @web.get("/api/notifications")
    def notifications(db=Depends(db_session), actor=Depends(current)):
        notices = db.execute(select(Notice, Grievance.reference).outerjoin(
            Grievance, and_(Notice.grievance == Grievance.id, scope(actor))
        ).where(Notice.recipient == actor.id).order_by(Notice.created.desc()).limit(80))
        return [{"id": item.id, "message": item.message, "read": item.read, "created": iso(item.created),
                 "reference": reference} for item, reference in notices]

    @web.post("/api/notifications/{identifier}/read")
    def read_notification(identifier: str, db=Depends(db_session), actor=Depends(current)):
        item = db.get(Notice, identifier)
        if not item or item.recipient != actor.id:
            raise HTTPException(404, "Notification not found.")
        item.read = True
        db.commit()
        return {"read": True}

    def sync_stamp(db, actor):
        latest, case_count = db.execute(select(func.max(Grievance.updated), func.count()).where(scope(actor))).one()
        notice_stamp, unread = db.execute(select(
            func.max(Notice.created), func.sum(sql_case((Notice.read.is_(False), 1), else_=0))
        ).where(Notice.recipient == actor.id)).one()
        risk_stamp = db.scalar(select(func.max(Risk.updated)).join(Grievance, Grievance.id == Risk.grievance)
                               .where(scope(actor)))
        return [iso(latest), case_count, iso(notice_stamp), unread or 0, iso(risk_stamp)]

    @web.get("/api/sync")
    def sync(db=Depends(db_session), actor=Depends(current)):
        return {"revision": sync_stamp(db, actor)}

    @web.get("/api/events")
    async def events(request: Request, _actor=Depends(current)):
        def snapshot():
            with sessions() as db:
                subject = authenticate(db, request)
                return sync_stamp(db, subject)

        async def stream():
            previous = None
            for _ in range(15):
                if await request.is_disconnected():
                    break
                try:
                    current_stamp = await run_in_threadpool(snapshot)
                except (HTTPException, OperationalError):
                    break
                if previous != current_stamp:
                    yield "event: update\ndata: changed\n\n"
                else:
                    yield ": heartbeat\n\n"
                previous = current_stamp
                await asyncio.sleep(3)

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})

    @web.post("/api/webhooks/mock")
    async def mock_webhook(request: Request):
        raw = await request.body()
        signature = request.headers.get("X-CivicSetu-Signature", "")
        if len(raw) > 4096 or not cfg.webhook_secret or not hmac.compare_digest(signature, webhook_signature(raw, cfg.webhook_secret)):
            raise HTTPException(403, "Invalid mock webhook signature.")
        try:
            body = json.loads(raw)
            identifier = body["notice"]
            if body["channel"] != "simulation" or not re.fullmatch("[a-f0-9]{32}", identifier):
                raise ValueError()
        except (KeyError, TypeError, ValueError) as error:
            raise HTTPException(422, "Invalid simulation payload.") from error

        def record():
            with sessions.begin() as db:
                if not receive_simulation(db, identifier):
                    raise HTTPException(404, "Notification not found.")
        await run_in_threadpool(record)
        return {"simulated": True}

    @web.post("/api/transcribe")
    def transcribe(audio: UploadFile, language: Annotated[Literal["en", "hi", "mr"], Form()],
                   request: Request, db=Depends(db_session), actor=Depends(current)):
        check_role(actor, "citizen")
        if not cfg.ai_url or not cfg.speech_model:
            raise HTTPException(503, "Voice transcription needs a configured speech provider. You can continue by typing.")
        formats = {"audio/webm": "webm", "audio/wav": "wav", "audio/mpeg": "mp3", "audio/ogg": "ogg",
                   "audio/mp4": "m4a", "audio/x-wav": "wav", "video/webm": "webm"}
        mime = (audio.content_type or "").split(";")[0]
        blob = audio.file.read(2 * MAX_UPLOAD + 1)
        if mime not in formats or not blob or len(blob) > 2 * MAX_UPLOAD:
            raise HTTPException(415, "Choose a supported audio file up to 10 MB.")
        try:
            result = provider(cfg, "audio/transcriptions", files={"file": (f"recording.{formats[mime]}", blob, mime)},
                              data={"language": language, "model": cfg.speech_model})
            transcript = result["text"].strip()
            if not transcript:
                raise ValueError("Empty transcript")
        except (httpx.HTTPError, KeyError, ValueError, AttributeError) as error:
            audit(db, None, SYSTEM, "TRANSCRIPTION", request.state.correlation, model=cfg.speech_model, outcome="failed")
            db.commit()
            raise HTTPException(503, "Transcription failed. Your written draft is still available.") from error
        audit(db, None, SYSTEM, "TRANSCRIPTION", request.state.correlation, model=cfg.speech_model, outcome="transcribed")
        db.commit()
        return {"text": transcript[:3000], "language": language}

    @web.get("/api/admin/workflow-traces")
    def workflow_traces(db=Depends(db_session), actor=Depends(current)):
        check_role(actor, "admin")
        rows = db.execute(select(Audit, Grievance.reference).join(Grievance, Grievance.id == Audit.grievance)
                          .where(scope(actor), Audit.actor == SYSTEM.id).order_by(Audit.id.desc()).limit(100))
        groups = {}
        for event, reference in rows:
            group = groups.setdefault((event.correlation, reference), {
                "correlation": event.correlation, "reference": reference, "created": iso(event.created), "steps": [],
            })
            group["steps"].append({"action": event.action, "status": event.state, "details": safe_trace_values(event)})
        for group in groups.values():
            group["steps"].reverse()
        return list(groups.values())

    @web.get("/api/admin/directory")
    def directory(db=Depends(db_session), actor=Depends(current)):
        check_role(actor, "admin")
        org = org_for(db, actor)
        departments = list(db.scalars(select(Department).where(Department.org == org.id).order_by(Department.name)))
        ids = [item.id for item in departments]
        locations = defaultdict(list)
        for division, location in db.execute(select(Jurisdiction.division, Jurisdiction.location).where(
            Jurisdiction.department.in_(ids)
        ).order_by(Jurisdiction.location)):
            locations[division].append(location)
        subdivisions = dict(db.execute(select(Subdivision.division, func.count()).join(
            Division, Division.id == Subdivision.division).where(Division.department.in_(ids))
            .group_by(Subdivision.division)).all())
        members = dict(db.execute(select(Membership.department, func.count()).where(
            Membership.org == org.id, Membership.active.is_(True)
        ).group_by(Membership.department)).all())
        divisions = defaultdict(list)
        for division in db.scalars(select(Division).where(Division.department.in_(ids)).order_by(Division.name)):
            divisions[division.department].append({"id": division.id, "name": division.name,
                "jurisdictions": locations[division.id], "subdivisions": subdivisions.get(division.id, 0)})
        return [{"id": item.id, "name": item.name, "divisions": divisions[item.id],
                 "active_memberships": members.get(item.id, 0)} for item in departments]

    @web.post("/api/admin/import")
    def import_pack(files: list[UploadFile], request: Request, db=Depends(db_session), actor=Depends(current)):
        check_role(actor, "admin")
        if len(files) != len(FILES) or {file.filename for file in files} != set(FILES):
            raise HTTPException(422, "Upload the three expected dataset filenames.")
        org = org_for(db, actor)
        contents = {}
        try:
            for file in files:
                raw = file.file.read(2_000_001)
                if len(raw) > 2_000_000:
                    raise ValueError("A CSV exceeds the 2 MB limit.")
                contents[file.filename] = raw.decode("utf-8-sig")
            counts = load_pack(db, contents, org.id, org.name, "Administrator-imported synthetic pack")
        except (UnicodeError, ValueError) as error:
            raise HTTPException(422, str(error)) from error
        audit(db, None, actor, "DATASET_IMPORTED", request.state.correlation, **counts)
        db.commit()
        return counts

    @web.post("/api/admin/staff")
    def change_staff(body: StaffChange, request: Request, db=Depends(db_session), actor=Depends(current)):
        check_role(actor, "admin")
        department = db.get(Department, body.department) if body.department else None
        division = db.get(Division, body.division) if body.division else None
        region = db.get(Region, body.region) if body.region else None
        needs_department = body.role not in {"district_authority", "state_authority"}
        if (needs_department and (not department or department.org != actor.org)) or (not needs_department and body.department):
            raise HTTPException(422, "Select a department for department-based roles.")
        if body.role in REGIONAL_AUTHORITIES:
            kind = "district" if body.role == "district_authority" else "state"
            if not region or region.kind != kind or body.division:
                raise HTTPException(422, f"Select the {kind} served by this authority.")
        elif body.region or (body.division and (not division or division.department != department.id)) or (
            body.role in {"worker", "officer"} and not division
        ):
            raise HTTPException(422, "Officers and workers require a division in their department.")
        if body.sensitive and not actor.sensitive:
            raise HTTPException(403, "Protected-case access requires a designated administrator.")
        profile = db.scalar(select(Profile).where(Profile.email == body.email.lower(), Profile.active.is_(True)))
        if not profile:
            raise HTTPException(404, "The active user must sign in before membership can be verified.")
        membership = db.scalar(select(Membership).where(Membership.profile == profile.id, Membership.org == actor.org))
        if membership and membership.role == "admin":
            raise HTTPException(403, "Administrator membership requires an organization-level provisioning operation.")
        new_membership = membership is None
        if new_membership:
            membership = Membership(profile=profile.id, org=actor.org)
        if body.supervisor_email:
            if body.role != "worker":
                raise HTTPException(422, "Only a worker can be assigned to a field supervisor.")
            supervisor = db.scalar(select(Membership.profile).join(Profile, Profile.id == Membership.profile).where(
                Profile.email == body.supervisor_email.lower(), Profile.active.is_(True), Membership.active.is_(True),
                Membership.org == actor.org, Membership.role == "supervisor", Membership.department == department.id,
                or_(Membership.division.is_(None), Membership.division == division.id),
            ))
            if not supervisor:
                raise HTTPException(422, "Choose an active supervisor in the same department and division.")
            membership.supervisor = supervisor
        elif ("supervisor_email" in body.model_fields_set or membership.role != body.role
              or membership.department != body.department or membership.division != body.division):
            membership.supervisor = None
        membership.department = department.id if department else None
        membership.division = division.id if division else None
        membership.region = region.id if region else None
        membership.role, membership.active, membership.sensitive = body.role, body.active, body.sensitive
        if new_membership:
            db.add(membership)
        audit(db, None, actor, "STAFF_MEMBERSHIP_UPDATED", request.state.correlation,
              member=profile.id, role=body.role, department=membership.department, region=membership.region,
              supervisor=membership.supervisor, active=body.active)
        db.commit()
        return {"active": body.active, "department": department.name if department else None, "role": body.role}

    def admin_department(db, actor, identifier):
        check_role(actor, "admin")
        department = db.get(Department, identifier)
        if not department or department.org != actor.org:
            raise HTTPException(404, "Department not found.")
        return department

    @web.post("/api/admin/divisions")
    def add_division(body: DivisionCreate, request: Request, db=Depends(db_session), actor=Depends(current)):
        department = admin_department(db, actor, body.department)
        division = Division(id=f"{department.id}-{uuid4().hex[:12]}", department=department.id, name=body.name)
        db.add(division)
        audit(db, None, actor, "DIVISION_CREATED", request.state.correlation, division=division.id, department=department.id)
        db.commit()
        return {"id": division.id, "name": division.name}

    @web.get("/api/admin/regional-routes")
    def inspect_route(department: str, region: str, db=Depends(db_session), actor=Depends(current)):
        admin_department(db, actor, department)
        path = region_path(db, region)
        exact = db.get(RegionalRoute, (department, region))
        effective = route_for(db, department, region)
        return {
            "exact": {"division": exact.division, "active": exact.active} if exact else None,
            "effective": {"division": db.get(Division, effective.division).name, "region": effective.region} if effective else None,
            "geography": [serialize_region(item) for item in path],
        }

    @web.put("/api/admin/regional-routes")
    def change_route(body: RouteChange, request: Request, db=Depends(db_session), actor=Depends(current)):
        department = admin_department(db, actor, body.department)
        region_path(db, body.region)
        division = db.get(Division, body.division)
        if not division or division.department != department.id:
            raise HTTPException(422, "Choose a division belonging to this department.")
        route = db.get(RegionalRoute, (department.id, body.region), with_for_update=True)
        if not route:
            route = RegionalRoute(department=department.id, region=body.region)
            db.add(route)
        route.division, route.active = division.id, body.active
        audit(db, None, actor, "REGIONAL_ROUTE_UPDATED", request.state.correlation, region=body.region,
              department=department.id, division=division.id, active=body.active)
        db.commit()
        return {"division": division.id, "active": body.active}

    @web.get("/api/admin/policies/{identifier}")
    def get_policy(identifier: str, db=Depends(db_session), actor=Depends(current)):
        check_role(actor, "admin")
        category = db.get(Category, identifier)
        if not category or category.org != actor.org:
            raise HTTPException(404, "Category policy not found.")
        return {key: category.escalation.get(key, field.default) for key, field in EscalationChange.model_fields.items()} | {
            "sla_hours": category.sla_hours, "photo_required": category.photo_required,
        }

    @web.put("/api/admin/policies/{identifier}")
    def change_policy(identifier: str, body: EscalationChange, request: Request, db=Depends(db_session), actor=Depends(current)):
        check_role(actor, "admin")
        category = db.get(Category, identifier, with_for_update=True)
        if not category or category.org != actor.org:
            raise HTTPException(404, "Category policy not found.")
        if body.level_3_hours <= body.level_2_hours:
            raise HTTPException(422, "Administrative intervention must occur after level two.")
        category.escalation = category.escalation | body.model_dump(exclude={"sla_hours", "photo_required"})
        if body.sla_hours is not None:
            category.sla_hours = body.sla_hours
        if body.photo_required is not None:
            category.photo_required = body.photo_required
        audit(db, None, actor, "ESCALATION_POLICY_UPDATED", request.state.correlation, policy=category.id)
        db.commit()
        return body.model_dump() | {"sla_hours": category.sla_hours, "photo_required": category.photo_required}

    @web.post("/api/admin/simulate/assess")
    def demo_assess(db=Depends(db_session), actor=Depends(current)):
        check_role(actor, "admin")
        if not cfg.demo:
            raise HTTPException(404, "Simulation is unavailable.")
        db.rollback()
        return {"assessed": assess(sessions), "simulated_deliveries": deliver(sessions, cfg)}

    return web


app = create_app()
