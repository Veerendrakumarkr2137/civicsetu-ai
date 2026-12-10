import argparse
import csv
from datetime import date
from hashlib import sha256
from io import StringIO
from pathlib import Path
import re
from urllib.request import urlopen

from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import DEMO_ACCOUNTS, PASSWORD, legacy_demo_staff_email
from .config import Settings
from .db import database
from .models import Category, Department, Division, History, Jurisdiction, Membership, Organization, Profile, Subdivision


DEMO_ORG = "hackfusion-demo"
SOURCE = "HackFusion 4 organizer synthetic pack"
FIXTURE = "CivicSetu development fixtures"
FILES = {
    "grievance_category_master.csv": "grievance_category_master-BBrN-qEO.csv",
    "department_directory.csv": "department_directory-CyhHxWN9.csv",
    "mock_grievance_history.csv": "mock_grievance_history-DQoWAPK0.csv",
}
HEADERS = {
    "department_directory.csv": "department_id department_name service_scope jurisdiction_type jurisdiction_mapping is_real_contact",
    "grievance_category_master.csv": "category_id category subcategory responsible_department_id sla_days sensitive identity_hiding auto_resolution_allowed policy_note default_priority",
    "mock_grievance_history.csv": "grievance_id complaint_text category_id department_id broad_location_taluka submission_date resolution_date resolution_text data_origin",
}
TERMS = {
    "C001": ["pothole", "potholes", "damaged road", "खड्डा", "खड्डे", "गड्ढा", "गड्ढे", "रस्ता खराब"],
    "C002": ["footpath", "sidewalk", "फुटपाथ", "पदपथ"],
    "C003": ["pipeline leak", "water leak", "पाइप लीक", "पाणी गळती"],
    "C004": ["water supply", "no water", "पानी नहीं", "पाणी येत नाही"],
    "C005": ["water quality", "dirty water", "गंदा पानी", "दूषित पाणी"],
    "C006": ["garbage collection", "waste collection", "कचरा नहीं", "कचरा उचल"],
    "C007": ["dumping", "litter", "कचरे का ढेर", "कचऱ्याचा ढीग"],
    "C008": ["blocked drain", "drainage", "नाली बंद", "गटार तुंबले"],
    "C009": ["streetlight", "street light", "स्ट्रीट लाइट", "पथदिवा"],
    "C010": ["exposed wire", "live wire", "electrical hazard", "खुला तार", "उघडी तार"],
    "C011": ["health centre", "health center", "hospital", "प्राथमिक स्वास्थ्य केंद्र", "रुग्णालय"],
    "C016": ["public park", "garden maintenance", "सार्वजनिक उद्यान", "बाग"],
    "C017": ["harassment", "women safety", "छेड़छाड़", "छेडछाड"],
    "C018": ["child protection", "child safety", "बाल सुरक्षा", "बाल संरक्षण"],
    "C020": ["government school", "school infrastructure", "सरकारी स्कूल", "शाळा"],
    "C021": ["bus shelter", "bus stop", "बस स्टॉप", "बस थांबा"],
    "C026": ["public safety", "death threat", "physical threat", "जान से मारने", "जीवे मारण्याची धमकी"],
    "C027": ["flooding", "storm damage", "बाढ़", "पूर"],
    "C030": ["confidential medical", "गोपनीय चिकित्सा", "गोपनीय वैद्यकीय"],
}
ROAD_FIELDS = ["anchor", "segment"]
FIELDS = {
    "C001": ROAD_FIELDS, "C002": ROAD_FIELDS, "C003": ["anchor", "duration"],
    "C004": ["anchor", "duration"], "C009": ["anchor", "duration"],
    "C010": ["anchor", "incident_time"], "C011": ["anchor", "service"],
    "C017": ["anchor", "incident_time"], "C018": ["anchor", "incident_time"],
    "C026": ["anchor", "incident_time"], "C030": ["anchor", "service"],
}


def rows(name: str, payload: str) -> list[dict]:
    reader = csv.DictReader(StringIO(payload.removeprefix("\ufeff")))
    missing = set(HEADERS[name].split()) - set(reader.fieldnames or ())
    if missing:
        raise ValueError(f"{name} is missing columns {', '.join(sorted(missing))}")
    records = list(reader)
    if not records or any(None in row or None in row.values() for row in records):
        raise ValueError(f"{name} has an empty or malformed row")
    return records


def flag(raw: str) -> bool:
    if raw.strip().casefold() not in {"true", "false"}:
        raise ValueError("Expected an explicit True or False flag")
    return raw.strip().casefold() == "true"


def scoped(org: str, code: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,36}", code) or len(org) + len(code) > 63:
        raise ValueError("Invalid source identifier")
    return code if org == DEMO_ORG else f"{org}:{code}"


def upsert(db: Session, cls, key: str, **fields):
    record = db.get(cls, key)
    if record is None:
        db.add(cls(id=key, **fields))
    else:
        for name, value in fields.items():
            setattr(record, name, value)


def load_pack(db: Session, contents: dict[str, str], org: str, name: str, provenance: str) -> dict:
    by_file = {filename: rows(filename, contents[filename]) for filename in FILES}
    depts = by_file["department_directory.csv"]
    categories = by_file["grievance_category_master.csv"]
    history = by_file["mock_grievance_history.csv"]
    for records, column in ((depts, "department_id"), (categories, "category_id"), (history, "grievance_id")):
        if len({row[column] for row in records}) != len(records):
            raise ValueError("Dataset has duplicate source IDs")
    directory = {row["department_id"]: row for row in depts}
    masters = {row["category_id"]: row for row in categories}
    upsert(db, Organization, org, name=name, provenance=provenance)
    db.flush()
    locations_by_department = {}
    for row in depts:
        if flag(row["is_real_contact"]):
            raise ValueError("This importer accepts synthetic directory records only")
        source_id = row["department_id"]
        dept = scoped(org, source_id)
        division = f"{dept}-DIV"
        upsert(db, Department, dept, org=org, name=row["department_name"])
        db.flush()
        upsert(db, Division, division, department=dept, name=f'{row["department_name"]} · district division')
        db.flush()
        mapping = re.sub(r"^All \d+ sample talukas:\s*", "", row["jurisdiction_mapping"], flags=re.I)
        locations = [location.strip() for location in mapping.split(";") if location.strip()]
        if not locations or any(len(location) > 120 or ":" in location for location in locations):
            raise ValueError(f"Review the jurisdiction mapping for {source_id}")
        locations_by_department[source_id] = set(locations)
        for location in locations:
            existing = db.scalar(select(Jurisdiction).where(Jurisdiction.department == dept, Jurisdiction.location == location))
            sub = existing.subdivision if existing and existing.subdivision else (
                f"{dept}-SUB-{sha256(location.encode()).hexdigest()[:8]}"
            )
            upsert(db, Subdivision, sub, division=division, name=location)
            if existing:
                existing.division, existing.subdivision = division, sub
            else:
                db.flush()
                db.add(Jurisdiction(department=dept, division=division, subdivision=sub, location=location))
        # Preserve existing cases while removing obsolete coordinates from the routing directory.
        for mapping in db.scalars(select(Jurisdiction).where(
            Jurisdiction.department == dept, Jurisdiction.location.not_in(locations)
        )):
            db.delete(mapping)
    for row in categories:
        code = row["category_id"]
        dept = row["responsible_department_id"]
        days = float(row["sla_days"])
        if dept not in directory or not 0 < days <= 365:
            raise ValueError(f"Invalid department or SLA for {code}")
        code_for_demo = code.removeprefix("DEMO-")
        upsert(db, Category, scoped(org, code), org=org, department=scoped(org, dept),
               label=f'{row["category"]} · {row["subcategory"]}',
               keywords=[row["subcategory"], *TERMS.get(code_for_demo, [])],
               required=FIELDS.get(code_for_demo, ["anchor"]),
               sensitive=flag(row["sensitive"]), hide_identity=flag(row["identity_hiding"]),
               auto_close=flag(row["auto_resolution_allowed"]), photo_required=code_for_demo == "C001",
               sla_hours=days * 24, provenance=provenance,
               escalation={"reminder_fraction": 0.5, "risk_fraction": 0.65, "level_2_hours": 24,
                           "level_3_hours": 48, "rejection_threshold": 2, "verification_hours": 24,
                           "source_policy": row["policy_note"], "priority": row["default_priority"]})
    db.flush()
    for row in history:
        category = masters.get(row["category_id"])
        if (not category or category["responsible_department_id"] != row["department_id"]
                or row["data_origin"] != "SYNTHETIC_DEMO"):
            raise ValueError(f'Invalid historical category, department or provenance for {row["grievance_id"]}')
        submitted = date.fromisoformat(row["submission_date"])
        resolved = date.fromisoformat(row["resolution_date"]) if row["resolution_date"] else None
        hours = (resolved - submitted).days * 24 if resolved else None
        if hours is not None and hours < 0:
            raise ValueError("Historical resolution predates submission")
        upsert(db, History, scoped(org, row["grievance_id"]),
               category=scoped(org, row["category_id"]), location=row["broad_location_taluka"],
               description=row["complaint_text"], resolution=row["resolution_text"], hours=hours,
               provenance=provenance)
    db.flush()
    return {"departments": len(depts), "categories": len(categories), "history": len(history)}


def demo_accounts(db: Session, password: str):
    department_ids = list(db.scalars(select(Department.id).where(Department.org == DEMO_ORG).order_by(Department.id)))
    road = next((value for value in department_ids if value.endswith("D001")), None)
    power = next((value for value in department_ids if value.endswith("D005")), None)
    if not road or not power:
        raise ValueError("Demo accounts require the roads and electricity demo departments")
    password_hash = PASSWORD.hash(password)
    for name, (email, full_name) in DEMO_ACCOUNTS.items():
        profile = db.scalar(select(Profile).where(Profile.email == email))
        if profile is None:
            profile = Profile(email=email, name=full_name, password_hash=password_hash)
            db.add(profile)
            db.flush()
        if name in {"citizen", "neighbor"}:
            continue
        electricity = name in {"other_officer", "power_worker", "power_supervisor"}
        role = "officer" if name == "other_officer" else name.removeprefix("power_")
        dept = power if electricity else (None if name == "admin" else road)
        existing = db.scalar(select(Membership).where(Membership.profile == profile.id, Membership.org == DEMO_ORG))
        if not existing:
            db.add(Membership(profile=profile.id, org=DEMO_ORG, department=dept, role=role,
                              division=f"{dept}-DIV" if role in {"officer", "worker"} else None,
                              sensitive=name == "admin" or electricity))
    for dept in set(department_ids) - {road, power}:
        for role in ("officer", "worker", "supervisor"):
            email = legacy_demo_staff_email(dept, role)
            profile = db.scalar(select(Profile).where(Profile.email == email))
            if profile:
                continue
            profile = Profile(email=email, name=f"{dept} simulated {role}", password_hash=password_hash)
            db.add(profile)
            db.flush()
            db.add(Membership(profile=profile.id, org=DEMO_ORG, department=dept, role=role,
                              division=f"{dept}-DIV" if role != "supervisor" else None, sensitive=True))
    return password_hash


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["fetch", "import"])
    parser.add_argument("--path", type=Path, default=Path(".data/official"))
    parser.add_argument("--org", default=DEMO_ORG)
    parser.add_argument("--name", default="Nanded district · simulation")
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--fixtures", action="store_true")
    args = parser.parse_args()
    if args.action == "fetch":
        args.path.mkdir(parents=True, exist_ok=True)
        for filename, asset in FILES.items():
            with urlopen(f"https://hackfusion.in/assets/{asset}", timeout=20) as response:
                contents = response.read(2_000_001)
            if len(contents) > 2_000_000:
                raise ValueError("Dataset exceeds the import size limit")
            rows(filename, contents.decode("utf-8-sig"))
            (args.path / filename).write_bytes(contents)
        return
    settings = Settings.from_env()
    _, sessions = database(settings.database)
    path = Path("fixtures") if args.fixtures else args.path
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,36}", args.org):
        parser.error("Choose an organization code up to 36 letters, digits, underscores or hyphens.")
    if args.demo and (not settings.demo or args.org != DEMO_ORG or not settings.database.startswith("sqlite:///")):
        parser.error("Enable CIVIC_DEMO on a local demo instance to provision simulated accounts")
    with sessions.begin() as db:
        counts = load_pack(db, {key: (path / key).read_text(encoding="utf-8-sig") for key in FILES},
                           args.org, args.name,
                           FIXTURE if args.fixtures else SOURCE)
        if args.demo:
            demo_accounts(db, "CivicSetu-demo-42")
    print(counts)


if __name__ == "__main__":
    main()
