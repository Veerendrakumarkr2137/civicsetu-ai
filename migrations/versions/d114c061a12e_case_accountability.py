"""Add persisted service milestones and higher-authority review tasks."""
from alembic import op
import sqlalchemy as sa

revision = "d114c061a12e"
down_revision = "b62232ea8a3d"
branch_labels = None
depends_on = None

TIMESTAMPS = ("original_deadline", "acknowledgement_due", "acknowledged_at", "progress_due", "last_progress_at")


def upgrade():
    for field in TIMESTAMPS:
        op.add_column("grievances", sa.Column(field, sa.DateTime()))
    op.add_column("grievances", sa.Column("priority", sa.Integer(), nullable=False, server_default="2"))
    op.add_column("grievances", sa.Column("priority_reason", sa.String(1200), nullable=False,
                                         server_default="Standard service request."))
    op.add_column("grievances", sa.Column("impact", sa.String(16), nullable=False, server_default="unspecified"))
    op.execute("UPDATE grievances SET original_deadline = deadline WHERE deadline IS NOT NULL")
    op.create_table(
        "case_reviews",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("grievance", sa.String(32), sa.ForeignKey("grievances.id"), nullable=False),
        sa.Column("trigger", sa.String(70), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("cycle", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("reviewer", sa.String(40), sa.ForeignKey("profiles.id")),
        sa.Column("created", sa.DateTime(), nullable=False),
        sa.Column("due", sa.DateTime(), nullable=False),
        sa.Column("acknowledged", sa.DateTime()),
        sa.Column("decided", sa.DateTime()),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("decision", sa.String(24)),
        sa.Column("finding", sa.String(30)),
        sa.Column("response", sa.Text()),
        sa.UniqueConstraint("grievance", "trigger"),
    )
    op.create_index("ix_case_reviews_queue", "case_reviews", ["grievance", "status"])
    if op.get_context().dialect.name == "postgresql":
        op.execute("ALTER TABLE public.case_reviews ENABLE ROW LEVEL SECURITY")
        op.execute("REVOKE ALL ON public.case_reviews FROM PUBLIC")
        for role in ("anon", "authenticated"):
            op.execute(f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN "
                       f"REVOKE ALL ON public.case_reviews FROM {role}; END IF; END $$")


def downgrade():
    op.drop_table("case_reviews")
    for field in (*TIMESTAMPS, "priority", "priority_reason", "impact"):
        op.drop_column("grievances", field)
