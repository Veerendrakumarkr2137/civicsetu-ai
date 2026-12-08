"""Add trace export state, immutable audit records, and hosted database guards.

Revision ID: 5d2fd61a91f4
Revises: 38f34c1ac25d
"""
from alembic import op
import sqlalchemy as sa

revision = "5d2fd61a91f4"
down_revision = "38f34c1ac25d"
branch_labels = None
depends_on = None

TABLES = (
    "organizations", "departments", "divisions", "subdivisions", "jurisdictions", "profiles",
    "staff_memberships", "login_sessions", "grievance_categories", "historical_grievances",
    "incidents", "grievances", "protected_citizen_identity", "grievance_drafts", "work_orders",
    "grievance_evidence", "citizen_feedback", "audit_events", "sla_risk_assessments",
    "escalation_events", "notifications", "notification_outbox", "webhook_receipts", "trace_exports",
)


def upgrade():
    op.create_table("trace_exports", sa.Column("name", sa.String(30), primary_key=True),
                    sa.Column("last_audit", sa.Integer(), nullable=False))
    if op.get_context().dialect.name == "sqlite":
        for action in ("UPDATE", "DELETE"):
            op.execute(f"CREATE TRIGGER civic_audit_{action.lower()} BEFORE {action} ON audit_events "
                       "BEGIN SELECT RAISE(ABORT, 'Audit events are append-only'); END")
        return
    if op.get_context().dialect.name != "postgresql":
        return
    op.execute("""
        CREATE FUNCTION public.civic_audit_immutable() RETURNS trigger LANGUAGE plpgsql SET search_path = ''
        AS $$ BEGIN RAISE EXCEPTION 'Audit events are append-only'; END; $$;
        CREATE TRIGGER civic_audit_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON public.audit_events
        FOR EACH STATEMENT EXECUTE FUNCTION public.civic_audit_immutable();
    """)
    joined = ", ".join(f"public.{table}" for table in TABLES)
    for table in TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"REVOKE ALL ON TABLE {joined} FROM PUBLIC")
    for role in ("anon", "authenticated"):
        op.execute(f"""
            DO $$ BEGIN
              IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                REVOKE ALL ON TABLE {joined} FROM {role};
              END IF;
            END $$;
        """)

    op.execute("""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'vector') THEN
            CREATE SCHEMA IF NOT EXISTS extensions;
            CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;
            IF to_regtype('extensions.vector') IS NOT NULL THEN
              CREATE TABLE public.historical_embeddings (
                history varchar(100) REFERENCES public.historical_grievances(id) ON DELETE CASCADE,
                model varchar(120), dimensions integer NOT NULL,
                embedding extensions.vector NOT NULL, PRIMARY KEY (history, model)
              );
              ALTER TABLE public.historical_embeddings ENABLE ROW LEVEL SECURITY;
              REVOKE ALL ON public.historical_embeddings FROM PUBLIC;
              IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                REVOKE ALL ON public.historical_embeddings FROM anon;
              END IF;
              IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                REVOKE ALL ON public.historical_embeddings FROM authenticated;
              END IF;
            END IF;
          END IF;
        END $$;
    """)
    op.execute("""
        DO $$ BEGIN
          IF to_regclass('storage.buckets') IS NOT NULL THEN
            INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
            VALUES ('grievance-evidence', 'grievance-evidence', false, 5242880, ARRAY['image/jpeg'])
            ON CONFLICT (id) DO UPDATE SET public = false, file_size_limit = 5242880,
              allowed_mime_types = ARRAY['image/jpeg'];
          END IF;
          IF to_regprocedure('auth.uid()') IS NOT NULL AND EXISTS (
              SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            CREATE SCHEMA IF NOT EXISTS civic_private;
            REVOKE ALL ON SCHEMA civic_private FROM PUBLIC;
            GRANT USAGE ON SCHEMA civic_private TO authenticated;
            EXECUTE $function$
              CREATE FUNCTION civic_private.can_read_case(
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
                      member.department = department_id AND (member.role = 'supervisor' OR (
                        member.division = division_id AND (member.role = 'officer' OR (
                          member.role = 'worker' AND EXISTS (
                            SELECT 1 FROM public.work_orders orders
                            WHERE orders.grievance = case_id AND orders.worker = member.profile
                              AND orders.cycle = current_cycle
                          )
                        ))
                      ))
                    ))
                )
              $scope$
            $function$;
            REVOKE ALL ON FUNCTION civic_private.can_read_case(text, text, text, text, boolean, integer) FROM PUBLIC;
            GRANT EXECUTE ON FUNCTION civic_private.can_read_case(text, text, text, text, boolean, integer) TO authenticated;
            GRANT SELECT (id, reference, status, category, department, division, deadline, updated)
              ON public.grievances TO authenticated;
            CREATE POLICY civic_scoped_case_status ON public.grievances FOR SELECT TO authenticated
              USING (civic_private.can_read_case(id, org, department, division, sensitive OR hide_identity, rejected));
            GRANT SELECT ON public.notifications TO authenticated;
            CREATE POLICY civic_own_notifications ON public.notifications FOR SELECT TO authenticated
              USING (recipient = (SELECT auth.uid())::text);
            IF EXISTS (SELECT 1 FROM pg_publication WHERE pubname = 'supabase_realtime')
               AND NOT EXISTS (SELECT 1 FROM pg_publication_tables WHERE pubname = 'supabase_realtime'
                               AND schemaname = 'public' AND tablename = 'notifications') THEN
              ALTER PUBLICATION supabase_realtime ADD TABLE public.notifications;
            END IF;
          END IF;
        END $$;
    """)


def downgrade():
    if op.get_context().dialect.name == "sqlite":
        op.execute("DROP TRIGGER civic_audit_update")
        op.execute("DROP TRIGGER civic_audit_delete")
    elif op.get_context().dialect.name == "postgresql":
        op.execute("DROP TRIGGER civic_audit_immutable ON public.audit_events")
        op.execute("DROP FUNCTION public.civic_audit_immutable()")
        op.execute("DROP POLICY IF EXISTS civic_own_notifications ON public.notifications")
        op.execute("DROP POLICY IF EXISTS civic_scoped_case_status ON public.grievances")
        op.execute("DROP FUNCTION IF EXISTS civic_private.can_read_case(text, text, text, text, boolean, integer)")
        op.execute("DROP TABLE IF EXISTS public.historical_embeddings")
        # Keep the database closed to client roles across a schema downgrade.
    op.drop_table("trace_exports")
