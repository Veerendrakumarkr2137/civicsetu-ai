"""Add reporting lines and geographic scopes for higher authorities."""
from alembic import op
import sqlalchemy as sa

revision = "e1804a63bded"
down_revision = "d114c061a12e"
branch_labels = None
depends_on = None


def upgrade():
    columns = (
        ("staff_memberships", "region", 32, "regions"),
        ("staff_memberships", "supervisor", 40, "profiles"),
        ("work_orders", "supervisor", 40, "profiles"),
    )
    for table, field, width, target in columns:
        if op.get_context().dialect.name == "sqlite":
            op.execute(f"ALTER TABLE {table} ADD COLUMN {field} VARCHAR({width}) REFERENCES {target}(id)")
        else:
            op.add_column(table, sa.Column(field, sa.String(width), sa.ForeignKey(f"{target}.id")))
    op.create_index("ix_staff_authority_scope", "staff_memberships", ["org", "role", "region"])


def downgrade():
    op.drop_index("ix_staff_authority_scope", table_name="staff_memberships")
    op.drop_column("work_orders", "supervisor")
    op.drop_column("staff_memberships", "supervisor")
    op.drop_column("staff_memberships", "region")
