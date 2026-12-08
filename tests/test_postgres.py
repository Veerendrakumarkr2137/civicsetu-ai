"""Run with CIVIC_TEST_POSTGRES_URL pointing to an empty, disposable PostgreSQL database."""
from datetime import timedelta
import os
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import ProgrammingError

from backend.catalog import FILES, FIXTURE, load_pack
from backend.auth import actor_for
from backend.cases import scope
from backend.config import Settings
from backend.db import database, now
from backend.intelligence import vector_history
from backend.models import CitizenIdentity, Grievance, Membership, Notice, Profile, Region


def test_postgres_rls_and_vector(monkeypatch):
    url = os.environ.get("CIVIC_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("Requires an empty, disposable PostgreSQL cluster with pgvector.")
    monkeypatch.setenv("CIVIC_DATABASE_URL", url)
    engine = create_engine(url)
    with engine.begin() as connection:
        assert connection.scalar(text("SELECT to_regclass('public.grievances') IS NULL"))
        connection.execute(text("CREATE ROLE anon NOLOGIN"))
        connection.execute(text("CREATE ROLE authenticated NOLOGIN"))
        connection.execute(text("CREATE SCHEMA auth"))
        connection.execute(text("""
            CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS
            $$ SELECT nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$
        """))
        connection.execute(text("GRANT USAGE ON SCHEMA auth TO authenticated"))
        connection.execute(text("CREATE SCHEMA storage"))
        connection.execute(text("""
            CREATE TABLE storage.buckets (
              id text primary key, name text, public boolean, file_size_limit bigint, allowed_mime_types text[]
            )
        """))
        connection.execute(text("CREATE PUBLICATION supabase_realtime"))
    command.upgrade(Config("alembic.ini"), "head")
    command.check(Config("alembic.ini"))

    _, sessions = database(url)
    identities = {kind: str(uuid4()) for kind in ("owner", "neighbor", "office", "other_sector", "other_org", "state", "wrong_state")}
    with sessions.begin() as db:
        files = {name: Path("fixtures", name).read_text(encoding="utf-8") for name in FILES}
        for org in ("district-a", "district-b"):
            load_pack(db, files, org, org, FIXTURE)
        for kind, identifier in identities.items():
            db.add(Profile(id=identifier, email=f"{kind}@civicsetu.test", name=kind))
        db.add_all([
            Region(id="S-X", kind="state", name="Test state", path="/S-X/", source="Test fixture"),
            Region(id="S-Y", kind="state", name="Other state", path="/S-Y/", source="Test fixture"),
        ])
        db.flush()
        db.add(Region(id="D-X", kind="district", name="Test district", parent="S-X", path="/S-X/D-X/", source="Test fixture"))
        db.flush()
        for kind, area in (("state", "S-X"), ("wrong_state", "S-Y")):
            db.add(Membership(profile=identities[kind], org="district-a", role="state_authority", region=area, sensitive=True))
        for kind, org, department in (("office", "district-a", "D001"), ("other_sector", "district-a", "D005"),
                                      ("other_org", "district-b", "D001")):
            dept = f"{org}:DEMO-{department}"
            db.add(Membership(profile=identities[kind], org=org, department=dept,
                              division=f"{dept}-DIV", role="officer", sensitive=True))
        row = Grievance(reference="GRV-POSTGRES", org="district-a", department="district-a:DEMO-D001",
                        division="district-a:DEMO-D001-DIV", category="district-a:DEMO-C001",
                        status="ASSIGNED", language="en", description="Confidential narrative example",
                        location="Nanded", region="D-X", facts={}, policy={}, sensitive=True, hide_identity=True,
                        request_key="postgres-test", deadline=now() + timedelta(days=1))
        db.add(row)
        db.flush()
        db.add(CitizenIdentity(grievance=row.id, citizen=identities["owner"]))
        db.add(Notice(grievance=row.id, recipient=identities["owner"], message="Synthetic notice"))
        assert db.scalar(text("SELECT public FROM storage.buckets WHERE id = 'grievance-evidence'")) is False
        db.execute(text("""
            INSERT INTO historical_embeddings (history, model, dimensions, embedding)
            VALUES ('district-a:DEMO-H1', 'test-embedding', 2, CAST('[1,0]' AS extensions.vector))
        """))
    for subject, identity in identities.items():
        with engine.begin() as connection:
            connection.execute(text("SET LOCAL ROLE authenticated"))
            connection.execute(text("SELECT set_config('request.jwt.claim.sub', :actor, true)"), {"actor": identity})
            expected = ["GRV-POSTGRES"] if subject in {"owner", "office"} else []
            assert list(connection.scalars(text("SELECT reference FROM grievances"))) == expected
            expected = ["Synthetic notice"] if subject == "owner" else []
            assert list(connection.scalars(text("SELECT message FROM notifications"))) == expected
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE authenticated"))
        assert connection.scalar(text("SELECT has_table_privilege(current_user, 'public.photo_captures', 'SELECT')")) is False
        assert connection.scalar(text("SELECT has_table_privilege(current_user, 'public.case_reviews', 'SELECT')")) is False
        assert connection.scalar(text("SELECT has_column_privilege(current_user, 'public.grievance_evidence', 'latitude', 'SELECT')")) is False
        with pytest.raises(ProgrammingError):
            connection.execute(text("SELECT description FROM grievances"))
        connection.rollback()
    monkeypatch.setattr("backend.intelligence.embedding", lambda *_: ("[1,0]", 2))
    with sessions() as db:
        for kind, expected in (("state", ["GRV-POSTGRES"]), ("wrong_state", [])):
            actor = actor_for(db, db.get(Profile, identities[kind]))
            assert list(db.scalars(select(Grievance.reference).where(scope(actor)))) == expected
        result = vector_history(db, "district-a:DEMO-C001", "sample", Settings(embedding_model="test-embedding"))
        assert result[0].id == "district-a:DEMO-H1" and result[0].similarity == pytest.approx(1)
    engine.dispose()
