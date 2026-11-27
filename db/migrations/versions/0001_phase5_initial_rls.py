"""Alembic Migration 0001: Initial Phase 5 Schema + PostgreSQL Row-Level Security."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0001_phase5_initial_rls"
down_revision = None
branch_labels = None
depends_on = None

RLS_TABLES = [
    "memory_records",
    "memory_metadata",
    "memory_embedding_records",
    "consent_records",
    "privacy_receipts",
]


def upgrade() -> None:
    bind = op.get_bind()
    from db.models import Base
    Base.metadata.create_all(bind)

    if bind.dialect.name == "postgresql":
        # Create restricted non-superuser, non-bypassrls application role
        op.execute(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'bookit_app') THEN
                    CREATE ROLE bookit_app NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS LOGIN;
                END IF;
            END $$;
            """
        )
        for tbl in RLS_TABLES:
            op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")
            op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY;")
            op.execute(
                f"""
                CREATE POLICY {tbl}_tenant_isolation ON {tbl}
                USING (owner_id = current_setting('app.current_user_id', true))
                WITH CHECK (owner_id = current_setting('app.current_user_id', true));
                """
            )
            op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {tbl} TO bookit_app;")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in RLS_TABLES:
            op.execute(f"DROP POLICY IF EXISTS {tbl}_tenant_isolation ON {tbl};")
            op.execute(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY;")
    from db.models import Base
    Base.metadata.drop_all(bind)
