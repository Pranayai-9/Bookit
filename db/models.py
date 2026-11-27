"""SQLAlchemy 2.0 ORM Models for Bookit Phase 5 Distributed Persistence & Outbox."""
from __future__ import annotations

import time
from typing import Optional

from sqlalchemy import Boolean, Float, Integer, LargeBinary, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class UserRow(Base):
    __tablename__ = "users"
    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    oidc_sub: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class PersonalAgentInstanceRow(Base):
    __tablename__ = "personal_agent_instances"
    agent_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    spiffe_id: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    endpoint_url: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="ACTIVE")


class MemoryRecordRow(Base):
    __tablename__ = "memory_records"
    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    tier: Mapped[str] = mapped_column(String(32), nullable=False)
    field: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    sensitivity: Mapped[str] = mapped_column(String(32), nullable=False)
    kek_version: Mapped[int] = mapped_column(Integer, default=1)
    nonce: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    expires_at: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class MemoryMetadataRow(Base):
    __tablename__ = "memory_metadata"
    memory_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.8)
    source: Mapped[str] = mapped_column(String(64), default="user")
    owner_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)


class MemoryEmbeddingRow(Base):
    __tablename__ = "memory_embedding_records"
    embedding_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    memory_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    model_id: Mapped[str] = mapped_column(String(128), nullable=False)
    dimensions: Mapped[int] = mapped_column(Integer, nullable=False)
    embedding_version: Mapped[str] = mapped_column(String(32), nullable=False)
    nonce: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    encrypted_vector: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


class TripSessionRow(Base):
    __tablename__ = "trip_sessions"
    trip_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    organizer_id: Mapped[str] = mapped_column(String(64), nullable=False)
    destination: Mapped[str] = mapped_column(String(128), nullable=False)
    social_context: Mapped[str] = mapped_column(String(32), nullable=False)
    state: Mapped[str] = mapped_column(String(64), default="CREATED")
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class TripParticipantRow(Base):
    __tablename__ = "trip_participants"
    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    trip_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    agent_id: Mapped[str] = mapped_column(String(64), nullable=False)


class DisclosureGrantRow(Base):
    __tablename__ = "disclosure_grants"
    grant_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    trip_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    max_level: Mapped[int] = mapped_column(Integer, nullable=False)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class ConsentRecordRow(Base):
    __tablename__ = "consent_records"
    consent_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    trip_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    transaction_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    purpose: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class CapabilityRecordRow(Base):
    __tablename__ = "capability_records"
    token_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    agent_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    trip_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    max_level: Mapped[int] = mapped_column(Integer, nullable=False)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[float] = mapped_column(Float, nullable=False)


class PreferenceProposalRow(Base):
    __tablename__ = "preference_proposals"
    proposal_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    trip_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    agent_id: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    audit_ref: Mapped[str] = mapped_column(String(128), nullable=False)


class GroupItineraryRow(Base):
    __tablename__ = "group_itineraries"
    itinerary_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    trip_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    snapshot_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    itinerary_json: Mapped[str] = mapped_column(Text, nullable=False)


class BookingSagaRow(Base):
    __tablename__ = "booking_sagas"
    saga_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    trip_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    option_id: Mapped[str] = mapped_column(String(128), nullable=False)
    state: Mapped[str] = mapped_column(String(64), nullable=False, default="CREATED")
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    updated_at: Mapped[float] = mapped_column(Float, default=time.time)


class BookingEventOutboxRow(Base):
    __tablename__ = "booking_events"
    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    saga_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    published: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class PrivacyReceiptRow(Base):
    __tablename__ = "privacy_receipts"
    receipt_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    trip_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    summary_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class AuditEventRow(Base):
    __tablename__ = "audit_events"
    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    agent_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    prev_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    entry_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    checkpoint_sig: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
