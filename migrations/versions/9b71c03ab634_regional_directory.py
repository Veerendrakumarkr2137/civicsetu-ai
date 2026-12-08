"""Add stable geography codes, scoped routing, and regional supervisor access."""
from alembic import op
import sqlalchemy as sa

revision = "9b71c03ab634"
down_revision = "5d2fd61a91f4"
branch_labels = None
depends_on = None


def supervisor_policy(regional):
    condition = "(member.division IS NULL OR member.division = division_id)" if regional else "true"
    # Preserve the original protected projection and tighten the supervisor branch.
    op.execute(f"""
        DO $$ BEGIN
          IF to_regprocedure('civic_private.can_read_case(text,text,text,text,boolean,integer)') IS NOT NULL THEN
            EXECUTE $definition$
              CREATE OR REPLACE FUNCTION civic_private.can_read_case(
                case_id text, organization_id text, department_id text, division_id text,
                restricted boolean, current_cycle integer
              ) RETURNS boolean
              LANGUAGE sql STABLE SECURITY DEFINER SET search_path = ''
              AS $scope$
                SELECT EXISTS (
                  SELECT 1 FROM public.protected_citizen_identity owner
                  JOIN public.profiles profile ON profile.id = owner.citizen AND profile.active
                  WHERE owner.grievance = case_id AND owner.citizen = (SELECT auth.uid())::text
                ) OR EXISTS (
                  SELECT 1 FROM public.staff_memberships member
                  JOIN public.profiles profile ON profile.id = member.profile AND profile.active
                  WHERE member.profile = (SELECT auth.uid())::text AND member.active AND member.org = organization_id
                    AND (NOT restricted OR member.sensitive)
                    AND (member.role = 'admin' OR (
                      member.department = department_id AND (
                        (member.role = 'supervisor' AND {condition}) OR
                        (member.division = division_id AND (member.role = 'officer' OR (
                          member.role = 'worker' AND EXISTS (
                            SELECT 1 FROM public.work_orders orders
                            WHERE orders.grievance = case_id AND orders.worker = member.profile
                              AND orders.cycle = current_cycle
                          )
                        )))
                      )
                    ))
                )
              $scope$
            $definition$;
          END IF;
        END $$;
    """)


def upgrade():
    op.create_table(
        "regions",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("name", sa.String(180), nullable=False),
        sa.Column("parent", sa.String(32), sa.ForeignKey("regions.id")),
        sa.Column("path", sa.String(140), nullable=False, unique=True),
        sa.Column("source", sa.String(40), nullable=False),
    )
    op.create_index("ix_regions_parent", "regions", ["parent"])
    op.create_table(
        "regional_routes",
        sa.Column("department", sa.String(64), sa.ForeignKey("departments.id"), primary_key=True),
        sa.Column("region", sa.String(32), sa.ForeignKey("regions.id"), primary_key=True),
        sa.Column("division", sa.String(80), sa.ForeignKey("divisions.id"), nullable=False),
        sa.Column("subdivision", sa.String(90), sa.ForeignKey("subdivisions.id")),
        sa.Column("active", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_regional_routes_region", "regional_routes", ["region"])
    if op.get_context().dialect.name == "sqlite":
        op.execute("ALTER TABLE grievances ADD COLUMN region VARCHAR(32) REFERENCES regions(id)")
    else:
        op.add_column("grievances", sa.Column("region", sa.String(32), sa.ForeignKey("regions.id")))
    op.create_index("ix_grievances_region", "grievances", ["region"])
    if op.get_context().dialect.name == "postgresql":
        for table in ("regions", "regional_routes"):
            op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"REVOKE ALL ON TABLE public.{table} FROM PUBLIC")
            for role in ("anon", "authenticated"):
                op.execute(f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN "
                           f"REVOKE ALL ON TABLE public.{table} FROM {role}; END IF; END $$")
        supervisor_policy(True)


def downgrade():
    if op.get_context().dialect.name == "postgresql":
        supervisor_policy(False)
    op.drop_index("ix_grievances_region", table_name="grievances")
    op.drop_column("grievances", "region")
    op.drop_table("regional_routes")
    op.drop_table("regions")
