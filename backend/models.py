from datetime import datetime
from uuid import uuid4

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column as col

from .db import Base, now


def key() -> str:
    return uuid4().hex


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[str] = col(String(48), primary_key=True)
    name: Mapped[str] = col(String(150))
    provenance: Mapped[str] = col(String(200))


class Department(Base):
    __tablename__ = "departments"
    id: Mapped[str] = col(String(64), primary_key=True)
    org: Mapped[str] = col(ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = col(String(150))


class Division(Base):
    __tablename__ = "divisions"
    id: Mapped[str] = col(String(80), primary_key=True)
    department: Mapped[str] = col(ForeignKey("departments.id"), index=True)
    name: Mapped[str] = col(String(150))


class Subdivision(Base):
    __tablename__ = "subdivisions"
    id: Mapped[str] = col(String(90), primary_key=True)
    division: Mapped[str] = col(ForeignKey("divisions.id"), index=True)
    name: Mapped[str] = col(String(150))


class Jurisdiction(Base):
    __tablename__ = "jurisdictions"
    __table_args__ = (UniqueConstraint("department", "location"),)
    id: Mapped[str] = col(String(32), primary_key=True, default=key)
    department: Mapped[str] = col(ForeignKey("departments.id"))
    division: Mapped[str] = col(ForeignKey("divisions.id"))
    subdivision: Mapped[str | None] = col(ForeignKey("subdivisions.id"))
    location: Mapped[str] = col(String(120), index=True)


class Region(Base):
    __tablename__ = "regions"
    id: Mapped[str] = col(String(32), primary_key=True)
    kind: Mapped[str] = col(String(16))
    name: Mapped[str] = col(String(180))
    parent: Mapped[str | None] = col(ForeignKey("regions.id"), index=True)
    path: Mapped[str] = col(String(140), unique=True)
    source: Mapped[str] = col(String(40))


class RegionalRoute(Base):
    __tablename__ = "regional_routes"
    department: Mapped[str] = col(ForeignKey("departments.id"), primary_key=True)
    region: Mapped[str] = col(ForeignKey("regions.id"), primary_key=True, index=True)
    division: Mapped[str] = col(ForeignKey("divisions.id"))
    subdivision: Mapped[str | None] = col(ForeignKey("subdivisions.id"))
    active: Mapped[bool] = col(Boolean, default=True)


class Profile(Base):
    __tablename__ = "profiles"
    id: Mapped[str] = col(String(40), primary_key=True, default=key)
    email: Mapped[str] = col(String(254), unique=True)
    name: Mapped[str] = col(String(150))
    password_hash: Mapped[str | None] = col(String(255))
    active: Mapped[bool] = col(Boolean, default=True)


class Membership(Base):
    __tablename__ = "staff_memberships"
    __table_args__ = (UniqueConstraint("profile", "org"), Index("ix_staff_authority_scope", "org", "role", "region"))
    id: Mapped[str] = col(String(32), primary_key=True, default=key)
    profile: Mapped[str] = col(ForeignKey("profiles.id"), index=True)
    org: Mapped[str] = col(ForeignKey("organizations.id"), index=True)
    department: Mapped[str | None] = col(ForeignKey("departments.id"))
    division: Mapped[str | None] = col(ForeignKey("divisions.id"))
    region: Mapped[str | None] = col(ForeignKey("regions.id"))
    supervisor: Mapped[str | None] = col(ForeignKey("profiles.id"))
    role: Mapped[str] = col(String(20))
    sensitive: Mapped[bool] = col(Boolean, default=False)
    active: Mapped[bool] = col(Boolean, default=True)


class LoginSession(Base):
    __tablename__ = "login_sessions"
    digest: Mapped[str] = col(String(64), primary_key=True)
    profile: Mapped[str] = col(ForeignKey("profiles.id"), index=True)
    expires: Mapped[datetime] = col(DateTime, index=True)


class Category(Base):
    __tablename__ = "grievance_categories"
    id: Mapped[str] = col(String(80), primary_key=True)
    org: Mapped[str] = col(ForeignKey("organizations.id"), index=True)
    department: Mapped[str] = col(ForeignKey("departments.id"))
    label: Mapped[str] = col(String(180))
    keywords: Mapped[list] = col(JSON)
    required: Mapped[list] = col(JSON)
    sensitive: Mapped[bool] = col(Boolean, default=False)
    hide_identity: Mapped[bool] = col(Boolean, default=False)
    auto_close: Mapped[bool] = col(Boolean, default=False)
    photo_required: Mapped[bool] = col(Boolean, default=False)
    sla_hours: Mapped[float] = col(Float)
    escalation: Mapped[dict] = col(JSON)
    provenance: Mapped[str] = col(String(200))


class History(Base):
    __tablename__ = "historical_grievances"
    id: Mapped[str] = col(String(100), primary_key=True)
    category: Mapped[str] = col(ForeignKey("grievance_categories.id"), index=True)
    location: Mapped[str] = col(String(120))
    description: Mapped[str] = col(Text)
    resolution: Mapped[str] = col(Text)
    hours: Mapped[float | None] = col(Float)
    provenance: Mapped[str] = col(String(200))


class Incident(Base):
    __tablename__ = "incidents"
    id: Mapped[str] = col(String(32), primary_key=True, default=key)
    org: Mapped[str] = col(ForeignKey("organizations.id"), index=True)
    category: Mapped[str] = col(ForeignKey("grievance_categories.id"))
    location: Mapped[str] = col(String(120))
    anchor: Mapped[str] = col(String(160))
    created: Mapped[datetime] = col(DateTime, default=now)
    previous: Mapped[str | None] = col(ForeignKey("incidents.id"))


class Grievance(Base):
    __tablename__ = "grievances"
    __table_args__ = (UniqueConstraint("org", "request_key"), Index("ix_grievances_scope", "org", "department", "division", "status"))
    id: Mapped[str] = col(String(32), primary_key=True, default=key)
    reference: Mapped[str] = col(String(24), unique=True)
    org: Mapped[str] = col(ForeignKey("organizations.id"))
    department: Mapped[str | None] = col(ForeignKey("departments.id"))
    division: Mapped[str | None] = col(ForeignKey("divisions.id"))
    subdivision: Mapped[str | None] = col(ForeignKey("subdivisions.id"))
    officer: Mapped[str | None] = col(ForeignKey("profiles.id"))
    incident: Mapped[str | None] = col(ForeignKey("incidents.id"), index=True)
    category: Mapped[str | None] = col(ForeignKey("grievance_categories.id"), index=True)
    status: Mapped[str] = col(String(40), default="SUBMITTED")
    language: Mapped[str] = col(String(2))
    description: Mapped[str] = col(Text)
    location: Mapped[str] = col(String(120))
    region: Mapped[str | None] = col(ForeignKey("regions.id"), index=True)
    facts: Mapped[dict] = col(JSON)
    policy: Mapped[dict] = col(JSON)
    sensitive: Mapped[bool] = col(Boolean)
    hide_identity: Mapped[bool] = col(Boolean)
    request_key: Mapped[str] = col(String(64))
    created: Mapped[datetime] = col(DateTime, default=now)
    updated: Mapped[datetime] = col(DateTime, default=now, onupdate=now)
    deadline: Mapped[datetime | None] = col(DateTime, index=True)
    original_deadline: Mapped[datetime | None] = col(DateTime)
    priority: Mapped[int] = col(Integer, default=2)
    priority_reason: Mapped[str] = col(String(1200), default="Standard service request.")
    impact: Mapped[str] = col(String(16), default="unspecified")
    acknowledgement_due: Mapped[datetime | None] = col(DateTime)
    acknowledged_at: Mapped[datetime | None] = col(DateTime)
    progress_due: Mapped[datetime | None] = col(DateTime)
    last_progress_at: Mapped[datetime | None] = col(DateTime)
    rejected: Mapped[int] = col(Integer, default=0)
    version: Mapped[int] = col(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class CitizenIdentity(Base):
    __tablename__ = "protected_citizen_identity"
    grievance: Mapped[str] = col(ForeignKey("grievances.id"), primary_key=True)
    citizen: Mapped[str] = col(ForeignKey("profiles.id"), index=True)


class Draft(Base):
    __tablename__ = "grievance_drafts"
    id: Mapped[str] = col(String(32), primary_key=True, default=key)
    citizen: Mapped[str] = col(ForeignKey("profiles.id"), index=True)
    org: Mapped[str] = col(ForeignKey("organizations.id"))
    created: Mapped[datetime] = col(DateTime, default=now)
    fields: Mapped[dict] = col(JSON)
    grievance: Mapped[str | None] = col(ForeignKey("grievances.id"), unique=True)
    version: Mapped[int] = col(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class WorkOrder(Base):
    __tablename__ = "work_orders"
    __table_args__ = (UniqueConstraint("grievance", "cycle"),)
    id: Mapped[str] = col(String(32), primary_key=True, default=key)
    grievance: Mapped[str] = col(ForeignKey("grievances.id"))
    worker: Mapped[str | None] = col(ForeignKey("profiles.id"), index=True)
    supervisor: Mapped[str | None] = col(ForeignKey("profiles.id"))
    cycle: Mapped[int] = col(Integer)
    status: Mapped[str] = col(String(20), default="UNASSIGNED")
    instructions: Mapped[str] = col(Text, default="")
    created: Mapped[datetime] = col(DateTime, default=now)
    completed: Mapped[datetime | None] = col(DateTime)


class Evidence(Base):
    __tablename__ = "grievance_evidence"
    id: Mapped[str] = col(String(32), primary_key=True, default=key)
    grievance: Mapped[str] = col(ForeignKey("grievances.id"), index=True)
    uploader: Mapped[str] = col(ForeignKey("profiles.id"))
    kind: Mapped[str] = col(String(15))
    cycle: Mapped[int] = col(Integer)
    content_type: Mapped[str] = col(String(60))
    size: Mapped[int] = col(Integer)
    checksum: Mapped[str] = col(String(64))
    created: Mapped[datetime] = col(DateTime, default=now)
    captured_at: Mapped[datetime | None] = col(DateTime)
    latitude: Mapped[float | None] = col(Float)
    longitude: Mapped[float | None] = col(Float)
    accuracy: Mapped[float | None] = col(Float)


class PhotoCapture(Base):
    __tablename__ = "photo_captures"
    id: Mapped[str] = col(String(32), primary_key=True, default=key)
    actor: Mapped[str] = col(ForeignKey("profiles.id"))
    target: Mapped[str] = col(String(32))
    kind: Mapped[str] = col(String(15))
    revision: Mapped[int] = col(Integer)
    issued: Mapped[datetime] = col(DateTime)
    expires: Mapped[datetime] = col(DateTime, index=True)


class Feedback(Base):
    __tablename__ = "citizen_feedback"
    __table_args__ = (UniqueConstraint("grievance", "cycle"),)
    id: Mapped[str] = col(String(32), primary_key=True, default=key)
    grievance: Mapped[str] = col(ForeignKey("grievances.id"))
    cycle: Mapped[int] = col(Integer)
    decision: Mapped[str] = col(String(12))
    reason: Mapped[str] = col(Text)
    created: Mapped[datetime] = col(DateTime, default=now)


class Audit(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = col(Integer, primary_key=True)
    grievance: Mapped[str | None] = col(ForeignKey("grievances.id"), index=True)
    actor: Mapped[str] = col(String(40))
    role: Mapped[str] = col(String(25))
    action: Mapped[str] = col(String(60))
    state: Mapped[str | None] = col(String(40))
    details: Mapped[dict] = col(JSON)
    correlation: Mapped[str] = col(String(32), index=True)
    created: Mapped[datetime] = col(DateTime, default=now)


class Risk(Base):
    __tablename__ = "sla_risk_assessments"
    grievance: Mapped[str] = col(ForeignKey("grievances.id"), primary_key=True)
    level: Mapped[str] = col(String(20))
    factors: Mapped[dict] = col(JSON)
    updated: Mapped[datetime] = col(DateTime, default=now)


class Escalation(Base):
    __tablename__ = "escalation_events"
    __table_args__ = (UniqueConstraint("grievance", "trigger"),)
    id: Mapped[str] = col(String(32), primary_key=True, default=key)
    grievance: Mapped[str] = col(ForeignKey("grievances.id"))
    trigger: Mapped[str] = col(String(40))
    level: Mapped[int] = col(Integer)
    authority: Mapped[str | None] = col(ForeignKey("profiles.id"))
    deadline: Mapped[datetime] = col(DateTime)
    state: Mapped[str] = col(String(40))
    factors: Mapped[dict] = col(JSON)
    created: Mapped[datetime] = col(DateTime, default=now)


class CaseReview(Base):
    __tablename__ = "case_reviews"
    __table_args__ = (
        UniqueConstraint("grievance", "trigger"), Index("ix_case_reviews_queue", "grievance", "status"),
    )
    id: Mapped[str] = col(String(32), primary_key=True, default=key)
    grievance: Mapped[str] = col(ForeignKey("grievances.id"))
    trigger: Mapped[str] = col(String(70))
    kind: Mapped[str] = col(String(24))
    cycle: Mapped[int] = col(Integer)
    status: Mapped[str] = col(String(24), default="OPEN")
    level: Mapped[int] = col(Integer)
    reviewer: Mapped[str | None] = col(ForeignKey("profiles.id"))
    created: Mapped[datetime] = col(DateTime, default=now)
    due: Mapped[datetime] = col(DateTime)
    acknowledged: Mapped[datetime | None] = col(DateTime)
    decided: Mapped[datetime | None] = col(DateTime)
    reason: Mapped[str] = col(Text)
    decision: Mapped[str | None] = col(String(24))
    finding: Mapped[str | None] = col(String(30))
    response: Mapped[str | None] = col(Text)


class Notice(Base):
    __tablename__ = "notifications"
    id: Mapped[str] = col(String(32), primary_key=True, default=key)
    grievance: Mapped[str] = col(ForeignKey("grievances.id"))
    recipient: Mapped[str] = col(ForeignKey("profiles.id"), index=True)
    message: Mapped[str] = col(String(240))
    created: Mapped[datetime] = col(DateTime, default=now)
    read: Mapped[bool] = col(Boolean, default=False)


class Outbox(Base):
    __tablename__ = "notification_outbox"
    notice: Mapped[str] = col(ForeignKey("notifications.id"), primary_key=True)
    status: Mapped[str] = col(String(25), default="PENDING", index=True)
    attempts: Mapped[int] = col(Integer, default=0)
    next_attempt: Mapped[datetime] = col(DateTime, default=now)
    last_error: Mapped[str | None] = col(String(80))


class WebhookReceipt(Base):
    __tablename__ = "webhook_receipts"
    notice: Mapped[str] = col(ForeignKey("notifications.id"), primary_key=True)
    created: Mapped[datetime] = col(DateTime, default=now)


class TraceExport(Base):
    __tablename__ = "trace_exports"
    name: Mapped[str] = col(String(30), primary_key=True)
    last_audit: Mapped[int] = col(Integer, default=0)
