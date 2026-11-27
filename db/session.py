"""Database Session Manager with Transaction-Scoped Tenant Isolation (PostgreSQL RLS + SQLite Dev)."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator, Optional

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from db.models import Base, MemoryRecordRow


class TenantIsolationError(PermissionError):
    """Raised when attempting an unscoped or cross-tenant database operation."""


class DatabaseSessionManager:
    """Manages SQLAlchemy engine, tenant context via SET LOCAL, and pool-safe resets."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self.is_postgres = database_url.startswith("postgresql")
        self.engine = create_engine(database_url, future=True, pool_pre_ping=True)
        self._Session = sessionmaker(bind=self.engine, expire_on_commit=False, future=True)

    def create_all(self) -> None:
        Base.metadata.create_all(self.engine)

    @contextmanager
    def tenant_session(self, verified_user_id: str) -> Iterator[Session]:
        """Bind a transaction-scoped tenant identity (SET LOCAL on Postgres) and reset on exit."""
        if not verified_user_id:
            raise TenantIsolationError("Missing verified_user_id for tenant session.")
        session = self._Session()
        session.info["tenant_id"] = verified_user_id
        try:
            if self.is_postgres:
                session.execute(
                    text("SET LOCAL app.current_user_id = :uid"),
                    {"uid": verified_user_id},
                )
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            if self.is_postgres:
                try:
                    session.execute(text("RESET app.current_user_id"))
                except Exception:
                    pass
            session.info.pop("tenant_id", None)
            session.close()

    @contextmanager
    def service_session(self) -> Iterator[Session]:
        """Non-memory orchestration session (Hub/Saga); cannot read MemoryRecordRow without tenant."""
        session = self._Session()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    @staticmethod
    def put_memory(session: Session, row: MemoryRecordRow) -> None:
        tenant = session.info.get("tenant_id")
        if not tenant or row.owner_id != tenant:
            raise TenantIsolationError(
                f"RLS/TENANT DENY: Session tenant '{tenant}' cannot write for owner '{row.owner_id}'."
            )
        session.merge(row)

    @staticmethod
    def list_memories(session: Session, requested_owner_id: Optional[str] = None) -> list[MemoryRecordRow]:
        tenant = session.info.get("tenant_id")
        if not tenant:
            raise TenantIsolationError("RLS/TENANT DENY: No active tenant context in session.")
        if requested_owner_id is not None and requested_owner_id != tenant:
            raise TenantIsolationError(
                f"RLS/TENANT DENY: Tenant '{tenant}' cannot query '{requested_owner_id}'."
            )
        return (
            session.query(MemoryRecordRow)
            .filter(MemoryRecordRow.owner_id == tenant)
            .all()
        )
