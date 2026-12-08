import argparse
from collections import Counter
import csv
from pathlib import Path
import re

from fastapi import HTTPException
from sqlalchemy import select

from .config import Settings
from .db import database
from .department_flow import department_rank
from .models import Department, Division, Membership, Profile, Region, RegionalRoute, key


SNAPSHOT = Path(__file__).resolve().parent.parent / "datasets" / "india-geography.csv"
LEVELS = ("state", "district", "subdistrict", "hobli")


def region_path(db, identifier):
    region = db.get(Region, identifier)
    if not region:
        raise HTTPException(422, "Choose a location from the geographic directory.")
    ids = region.path.strip("/").split("/")
    rows = {item.id: item for item in db.scalars(select(Region).where(Region.id.in_(ids)))}
    return [rows[item] for item in ids]


def serialize_region(region, has_children=None):
    return {"id": region.id, "name": region.name, "kind": region.kind, "parent": region.parent,
            "source": region.source, "has_children": has_children}


def route_for(db, department, identifier):
    ids = [item.id for item in region_path(db, identifier)]
    routes = {item.region: item for item in db.scalars(select(RegionalRoute).where(
        RegionalRoute.department == department, RegionalRoute.region.in_(ids)
    ))}
    for identifier in reversed(ids):
        if route := routes.get(identifier):
            return route if route.active else None
    return None


def read_snapshot(path):
    imports = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if set(reader.fieldnames or ()) != {"id", "kind", "name", "parent", "source"}:
            raise ValueError("Expected id, kind, name, parent and source geography columns.")
        for row in reader:
            key, kind, name, parent, source = (row[field].strip() for field in ("id", "kind", "name", "parent", "source"))
            if (key in imports or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", key) or kind not in LEVELS
                    or not 1 <= len(name) <= 180 or not 1 <= len(source) <= 40):
                raise ValueError(f"Invalid or duplicate geographic identifier {key}.")
            imports[key] = {"id": key, "kind": kind, "name": name, "parent": parent or None, "source": source}
    if not imports:
        raise ValueError("The geography snapshot is empty.")
    for row in sorted(imports.values(), key=lambda row: LEVELS.index(row["kind"])):
        index = LEVELS.index(row["kind"])
        parent = imports.get(row["parent"])
        if index == 0 and row["parent"] or index and (not parent or parent["kind"] != LEVELS[index - 1]):
            raise ValueError(f"Invalid parent for geographic identifier {row['id']}.")
        row["path"] = f"{parent['path'] if parent else '/'}{row['id']}/"
        yield row


def import_snapshot(db, path):
    incoming = list(read_snapshot(path))
    existing = {row.id: row for row in db.scalars(select(Region))}
    for kind in LEVELS:
        for row in (item for item in incoming if item["kind"] == kind):
            if current := existing.get(row["id"]):
                if current.parent != row["parent"] or current.kind != row["kind"]:
                    raise ValueError(f"Geographic code {current.id} changed hierarchy. Review existing routes before migrating it.")
                current.name, current.source = row["name"], row["source"]
            else:
                db.add(Region(**row))
        db.flush()
    return dict(Counter(row["kind"] for row in incoming))


def demo_staff_email(state, department, role):
    return f"{role}+{state.lower()}+{department.lower()}@civicsetu.test"


def seed_demo_regions(db, org, password_hash):
    states = list(db.scalars(select(Region).where(Region.kind == "state").order_by(Region.id)))
    departments = list(db.scalars(select(Department).where(Department.org == org).order_by(Department.id)))
    routes = {(item.department, item.region) for item in db.scalars(select(RegionalRoute))}
    divisions = set(db.scalars(select(Division.id)))
    profiles = {email: profile for email, profile in db.execute(select(Profile.email, Profile.id))}
    members = {member.profile: member for member in db.scalars(select(Membership).where(Membership.org == org))}
    new_members = []

    def seed_account(region, department, role, name, division=None, reporting_region=None):
        email = demo_staff_email(region.id, department or "oversight", role)
        if email not in profiles:
            profiles[email] = key()
            db.add(Profile(id=profiles[email], email=email, name=name, password_hash=password_hash))
        profile = profiles[email]
        if profile not in members:
            member = Membership(profile=profile, org=org, department=department, division=division, role=role,
                                region=reporting_region, sensitive=True)
            members[profile] = member
            new_members.append(member)
        return members[profile]

    for state in states:
        seed_account(state, None, "state_authority", f"{state.name} state authority", reporting_region=state.id)
        for dept in departments:
            division = f"{dept.id}-{state.id}"
            if division not in divisions:
                db.add(Division(id=division, department=dept.id, name=f"{state.name} dispatch"))
            if (dept.id, state.id) not in routes:
                db.add(RegionalRoute(department=dept.id, region=state.id, division=division))
            seed_account(state, dept.id, "officer", f"{state.name} officer", division)
            supervisor = seed_account(state, dept.id, "supervisor", f"{state.name} supervisor", division)
            worker = seed_account(state, dept.id, "worker", f"{state.name} worker", division)
            if department_rank(dept.id) is not None:
                seed_account(state, dept.id, "department_head", f"{state.name} department head", reporting_region=state.id)
                if (not worker.supervisor and worker.role == "worker" and supervisor.role == "supervisor"
                        and worker.department == dept.id == supervisor.department and worker.division == division == supervisor.division):
                    # Add the link after newly created profiles are persisted.
                    worker.supervisor = supervisor.profile
    for district in db.scalars(select(Region).where(Region.kind == "district")):
        seed_account(district, None, "district_authority", f"{district.name} Deputy Commissioner", reporting_region=district.id)
    for member in new_members:
        db.add(member)
        db.flush()
    if states and not routes:
        # Keep the existing Nanded demo accounts in their current divisions.
        existing = list(db.scalars(select(Membership).where(
            Membership.org == org, Membership.role == "supervisor", Membership.division.is_(None)
        )))
        for member in existing:
            if f"{member.department}-DIV" in divisions:
                member.division = f"{member.department}-DIV"


def main():
    parser = argparse.ArgumentParser(description="Import a sourced geography snapshot.")
    parser.add_argument("path", type=Path, nargs="?", default=SNAPSHOT)
    args = parser.parse_args()
    _, sessions = database(Settings.from_env().database)
    with sessions.begin() as db:
        print(import_snapshot(db, args.path))


if __name__ == "__main__":
    main()
