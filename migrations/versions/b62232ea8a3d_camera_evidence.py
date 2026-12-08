"""Store browser capture location and short-lived photo capture sessions."""
from alembic import op
import sqlalchemy as sa

revision = "b62232ea8a3d"
down_revision = "9b71c03ab634"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("grievance_evidence", sa.Column("captured_at", sa.DateTime()))
    for field in ("latitude", "longitude", "accuracy"):
        op.add_column("grievance_evidence", sa.Column(field, sa.Float()))
    op.create_table(
        "photo_captures",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("actor", sa.String(40), sa.ForeignKey("profiles.id"), nullable=False),
        sa.Column("target", sa.String(32), nullable=False),
        sa.Column("kind", sa.String(15), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("issued", sa.DateTime(), nullable=False),
        sa.Column("expires", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_photo_captures_expires", "photo_captures", ["expires"])
    if op.get_context().dialect.name == "postgresql":
        op.execute("ALTER TABLE public.photo_captures ENABLE ROW LEVEL SECURITY")
        op.execute("REVOKE ALL ON public.photo_captures FROM PUBLIC")
        for role in ("anon", "authenticated"):
            op.execute(f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN "
                       f"REVOKE ALL ON public.photo_captures FROM {role}; END IF; END $$")


def downgrade():
    op.drop_table("photo_captures")
    for field in ("latitude", "longitude", "accuracy", "captured_at"):
        op.drop_column("grievance_evidence", field)
