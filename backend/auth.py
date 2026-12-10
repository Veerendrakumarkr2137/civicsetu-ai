from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import HTTPException, Request, Response
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import Settings
from .db import now
from .models import LoginSession, Membership, Profile


COOKIE = "civic_session"
PASSWORD = PasswordHasher()
DEMO_ACCOUNTS = {
    "citizen": ("citizen@civicsetu.test", "Asha Patil"),
    "neighbor": ("neighbor@civicsetu.test", "Ravi Shinde"),
    "officer": ("officer@civicsetu.test", "Division officer"),
    "worker": ("worker@civicsetu.test", "Field worker"),
    "supervisor": ("supervisor@civicsetu.test", "Department supervisor"),
    "admin": ("admin@civicsetu.test", "Platform administrator"),
    "other_officer": ("other-officer@civicsetu.test", "Independent department officer"),
    "power_worker": ("power-worker@civicsetu.test", "Electricity field worker"),
    "power_supervisor": ("power-supervisor@civicsetu.test", "Electricity supervisor"),
}


def legacy_demo_staff_email(department: str, role: str) -> str:
    code = department.rsplit(":", 1)[-1].removeprefix("DEMO-")
    if code == "D001":
        return DEMO_ACCOUNTS[role][0]
    if code == "D005":
        return DEMO_ACCOUNTS["other_officer" if role == "officer" else f"power_{role}"][0]
    return f"{role}+{department.lower()}@civicsetu.test"


@dataclass(frozen=True)
class Actor:
    id: str
    name: str
    role: str
    org: str | None = None
    department: str | None = None
    division: str | None = None
    sensitive: bool = False
    region: str | None = None


def digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def issue(db: Session, response: Response, profile: Profile, settings: Settings):
    token = secrets.token_urlsafe(32)
    lifetime = timedelta(hours=8)
    db.add(LoginSession(digest=digest(token), profile=profile.id, expires=now() + lifetime))
    response.set_cookie(COOKIE, token, httponly=True, secure=settings.secure_cookie,
                        samesite="lax", max_age=int(lifetime.total_seconds()))


def actor_for(db: Session, profile: Profile) -> Actor:
    membership = db.scalar(select(Membership).where(
        Membership.profile == profile.id, Membership.active.is_(True)
    ).order_by(Membership.id).limit(1))
    if membership:
        return Actor(profile.id, profile.name, membership.role, membership.org,
                     membership.department, membership.division, membership.sensitive, membership.region)
    return Actor(profile.id, profile.name, "citizen")


def authenticate(db: Session, request: Request) -> Actor:
    token = request.cookies.get(COOKIE, "")
    session = db.get(LoginSession, digest(token)) if 40 <= len(token) <= 80 else None
    profile = db.get(Profile, session.profile) if session and session.expires > now() else None
    if not profile or not profile.active:
        raise HTTPException(401, "Sign in to continue.")
    return actor_for(db, profile)


def check_role(actor: Actor, *roles: str):
    if actor.role not in roles:
        raise HTTPException(403, "Your workspace does not permit this action.")


def login(db: Session, settings: Settings, email: str, password: str) -> Profile:
    if settings.supabase_url and not settings.demo:
        try:
            result = httpx.post(
                f"{settings.supabase_url}/auth/v1/token",
                params={"grant_type": "password"},
                headers={"apikey": settings.supabase_key},
                json={"email": email, "password": password}, timeout=8,
            )
            if result.status_code in (400, 401, 422):
                raise HTTPException(401, "Sign-in failed. Check your account details.")
            result.raise_for_status()
            user = result.json()["user"]
            profile = db.get(Profile, user["id"])
            if profile is None:
                profile = Profile(id=user["id"], email=user["email"], name=user["email"].split("@")[0])
                db.add(profile)
                db.flush()
        except (httpx.HTTPError, KeyError, ValueError) as error:
            raise HTTPException(503, "The sign-in provider is temporarily unavailable.") from error
    elif settings.demo:
        profile = db.scalar(select(Profile).where(Profile.email == email.lower()))
        try:
            if not profile or not profile.password_hash or not PASSWORD.verify(profile.password_hash, password):
                raise HTTPException(401, "Sign-in failed. Check your account details.")
        except VerificationError as error:
            raise HTTPException(401, "Sign-in failed. Check your account details.") from error
    else:
        raise HTTPException(503, "Configure the sign-in provider before accepting users.")
    if not profile.active:
        raise HTTPException(401, "Sign-in failed. Check your account details.")
    return profile
