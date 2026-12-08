"""Initialize a dedicated local demo database, then run the API."""
import argparse
from pathlib import Path
import os

from alembic import command
from alembic.config import Config
import uvicorn

from .catalog import DEMO_ORG, FILES, FIXTURE, SOURCE, demo_accounts, load_pack
from .config import Settings
from .db import database
from .geography import SNAPSHOT, import_snapshot, seed_demo_regions
from .models import Organization, Region
from sqlalchemy import select


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--fixtures", action="store_true")
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()
    os.environ["CIVIC_DEMO"] = "1"
    os.environ.setdefault("CIVIC_INSECURE_COOKIE", "1")
    settings = Settings.from_env()
    if not settings.database.startswith("sqlite:///"):
        parser.error("Use a dedicated SQLite database for simulated accounts.")
    command.upgrade(Config("alembic.ini"), "head")
    engine, sessions = database(settings.database)
    directory = Path(".data/official")
    official = not args.fixtures and all((directory / filename).is_file() for filename in FILES)
    source = directory if official else Path("fixtures")
    with sessions.begin() as db:
        if not db.get(Organization, DEMO_ORG):
            files = {filename: (source / filename).read_text(encoding="utf-8-sig") for filename in FILES}
            counts = load_pack(db, files, DEMO_ORG, "Nanded district · simulation", SOURCE if official else FIXTURE)
            print(f"Imported {counts}.", flush=True)
        password_hash = demo_accounts(db, "CivicSetu-demo-42")
        if SNAPSHOT.is_file():
            if not db.scalar(select(Region.id).limit(1)):
                print(f"Loaded geography {import_snapshot(db, SNAPSHOT)}.", flush=True)
            seed_demo_regions(db, DEMO_ORG, password_hash)
            org = db.get(Organization, DEMO_ORG)
            if org.name == "Nanded district · simulation":
                org.name = "CivicSetu India · regional simulation"
    engine.dispose()
    if not args.prepare_only:
        uvicorn.run("backend.main:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
