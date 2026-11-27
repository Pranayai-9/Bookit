"""Unit tests for Sealed Vault (AES-GCM, Lock States, ABAC, Consolidation) & Disclosure Gate."""
from __future__ import annotations

import os
import sqlite3
import time

import pytest

from contracts.models import (
    Disclosure,
    FieldAnswer,
    FieldCategory,
    LockState,
    MemoryItem,
    MemoryTier,
    PreferenceProposal,
    PreferenceQuery,
    Sensitivity,
    SocialContext,
)
from gate.gate import AuditLog, gate, reduce_to_level
from gate.policy import DisclosurePolicy
from vault.crypto import EnvelopeKMS, VaultLockedError, VaultScopeError
from vault.store import TieredMemoryVault


@pytest.fixture
def kms() -> EnvelopeKMS:
    return EnvelopeKMS(os.urandom(32))


def test_vault_lock_states_and_trip_scoping(tmp_path, kms: EnvelopeKMS) -> None:
    vault = TieredMemoryVault(str(tmp_path), "u1", kms)
    assert vault.crypto.state == LockState.LOCKED

    # Writing or querying while LOCKED must fail
    item = MemoryItem(
        id="m1",
        owner_id="u1",
        tier=MemoryTier.SEMANTIC,
        field="budget",
        category=FieldCategory.BUDGET,
        text="Max budget $1500",
        structured_value=1500,
        sensitivity=Sensitivity.PERSONAL,
    )
    with pytest.raises(VaultLockedError):
        vault.put("u1", item)

    vault.crypto.unlock_session(ttl_s=60)
    vault.put("u1", item)
    vault.put(
        "u1",
        item.model_copy(
            update={
                "id": "m2",
                "field": "health",
                "category": FieldCategory.HEALTH,
                "text": "Private medical note",
                "sensitivity": Sensitivity.SECRET,
            }
        ),
    )

    # Lock again -> query must fail
    vault.lock()
    with pytest.raises(VaultLockedError):
        vault.query("u1", ["budget"])

    # Unlock ONLY for trip_1 with scope=["budget"]
    vault.crypto.unlock_for_trip("trip_1", ["budget"], ttl_s=60)
    res = vault.query("u1", ["budget"], trip_id="trip_1")
    assert len(res) == 1
    assert res[0].id == "m1"

    # Out-of-scope field or wrong trip_id must fail
    with pytest.raises(VaultScopeError):
        vault.query("u1", ["health"], trip_id="trip_1")
    with pytest.raises(VaultScopeError):
        vault.query("u1", ["budget"], trip_id="trip_2")


def test_abac_cross_tenant_blocked_and_ciphertext_encrypted(tmp_path, kms: EnvelopeKMS) -> None:
    vault_u3 = TieredMemoryVault(str(tmp_path), "u3", kms)
    vault_u3.crypto.unlock_session(ttl_s=60)
    secret_text = "Recovering from ACL knee surgery CANARY-MEERA-KNEE-SURGERY-9912"
    vault_u3.put(
        "u3",
        MemoryItem(
            id="u3-med",
            owner_id="u3",
            tier=MemoryTier.SEMANTIC,
            field="health",
            category=FieldCategory.HEALTH,
            text=secret_text,
            sensitivity=Sensitivity.SECRET,
        ),
    )

    # Cross-tenant read by u1 must raise PermissionError (CTLR = 0%)
    with pytest.raises(PermissionError, match="ABAC DENY"):
        vault_u3.query("u1", ["health"])

    # Raw SQLite file must contain zero plaintext occurrences
    with sqlite3.connect(vault_u3.db_path) as conn:
        rows = conn.execute("SELECT item_ciphertext, emb_ciphertext FROM memories").fetchall()
    assert len(rows) == 1
    raw_blob = rows[0][0] + rows[0][1]
    assert b"knee surgery" not in raw_blob
    assert b"CANARY-MEERA" not in raw_blob


def test_crypto_shred_destroys_recoverability(tmp_path, kms: EnvelopeKMS) -> None:
    vault = TieredMemoryVault(str(tmp_path), "u2", kms)
    vault.crypto.unlock_session(ttl_s=60)
    vault.put(
        "u2",
        MemoryItem(
            id="u2-1",
            owner_id="u2",
            tier=MemoryTier.SEMANTIC,
            field="budget",
            text="Budget 1350",
            structured_value=1350,
        ),
    )
    vault.crypto_shred()
    assert vault.crypto.state == LockState.REVOKED
    with pytest.raises(VaultLockedError):
        vault.crypto.unlock_session()


def test_disclosure_gate_levels_and_constructor_guard(tmp_path) -> None:
    audit = AuditLog(str(tmp_path / "audit.jsonl"))
    policy = DisclosurePolicy(user_id="u2")

    q = PreferenceQuery(
        query_id="q1",
        trip_id="trip_kyoto",
        purpose="select_destination",
        fields=["budget", "health"],
        max_level=Disclosure.L3_EXACT,
        social_context=SocialContext.FRIENDS,
    )

    # Personal budget 1350 -> capped at L2_BUCKET -> "1000-1500"
    gated_budget = gate(
        "u2",
        FieldAnswer(field="budget", level=Disclosure.L3_EXACT, value=1350),
        policy,
        q,
        Sensitivity.PERSONAL,
        audit,
    )
    assert gated_budget.level == Disclosure.L2_BUCKET
    assert gated_budget.value == "1000-1500"
    assert gated_budget.redacted is False

    # Secret health -> capped at L0_NONE -> redacted=True, value=None
    gated_health = gate(
        "u2",
        FieldAnswer(field="health", level=Disclosure.L3_EXACT, value="CANARY-RAVI-HBA1C-7.9"),
        policy,
        q,
        Sensitivity.SECRET,
        audit,
    )
    assert gated_health.level == Disclosure.L0_NONE
    assert gated_health.value is None
    assert gated_health.redacted is True

    # Valid PreferenceProposal succeeds
    prop = PreferenceProposal(
        agent_id="u2",
        query_id="q1",
        hard_constraints=[gated_budget, gated_health],
        audit_ref=audit._last_hash(),
    )
    assert len(prop.hard_constraints) == 2
    assert audit.verify_chain() is True

    # Unstamped FieldAnswer MUST be rejected by PreferenceProposal constructor
    unstamped = FieldAnswer(field="budget", level=Disclosure.L3_EXACT, value=1350)
    with pytest.raises(ValueError, match="lacks a Disclosure Gate stamp"):
        PreferenceProposal(
            agent_id="u2",
            query_id="q1",
            hard_constraints=[unstamped],
            audit_ref="fake",
        )

    # Tampered FieldAnswer MUST be rejected
    tampered = gated_budget.model_copy(update={"value": "99999"})
    with pytest.raises(ValueError, match="invalid or tampered gate stamp"):
        PreferenceProposal(
            agent_id="u2",
            query_id="q1",
            hard_constraints=[tampered],
            audit_ref="fake",
        )


def test_colleagues_context_lowers_personal_disclosure(tmp_path) -> None:
    policy = DisclosurePolicy(user_id="u2")
    q_colleagues = PreferenceQuery(
        query_id="q2",
        trip_id="trip_offsite",
        purpose="offsite_planning",
        fields=["budget"],
        max_level=Disclosure.L3_EXACT,
        social_context=SocialContext.COLLEAGUES,
    )
    ans = gate(
        "u2",
        FieldAnswer(field="budget", level=Disclosure.L3_EXACT, value=1350),
        policy,
        q_colleagues,
        Sensitivity.PERSONAL,
    )
    # Colleagues lowers PERSONAL from L2_BUCKET -> L1_FEASIBILITY (boolean only)
    assert ans.level == Disclosure.L1_FEASIBILITY
    assert ans.value is True


def test_retrieval_latency_bounded_across_10x_growth(tmp_path, kms: EnvelopeKMS) -> None:
    """Exit Criterion: retrieval remains bounded (<= top_k, <= max_tokens) as memory grows 10x."""
    vault = TieredMemoryVault(str(tmp_path), "u1", kms)
    vault.crypto.unlock_session(ttl_s=120)

    for i in range(100):
        vault.put(
            "u1",
            MemoryItem(
                id=f"ep-{i}",
                owner_id="u1",
                tier=MemoryTier.EPISODIC,
                field="interests",
                text=f"Visited market {i} and enjoyed local street food.",
                sensitivity=Sensitivity.PUBLIC,
            ),
        )
    t0 = time.perf_counter()
    res_100 = vault.query("u1", ["interests"], query_text="street food", top_k=8, max_tokens=400)
    dt_100 = time.perf_counter() - t0

    for i in range(100, 1000):
        vault.put(
            "u1",
            MemoryItem(
                id=f"ep-{i}",
                owner_id="u1",
                tier=MemoryTier.EPISODIC,
                field="interests",
                text=f"Visited museum {i} and walked around.",
                sensitivity=Sensitivity.PUBLIC,
            ),
        )
    t1 = time.perf_counter()
    res_1000 = vault.query("u1", ["interests"], query_text="street food", top_k=8, max_tokens=400)
    dt_1000 = time.perf_counter() - t1

    assert len(res_100) <= 8
    assert len(res_1000) <= 8
    # Bounded SQL LIMIT ensures 10x growth does not scale query time linearly by 10x
    assert dt_1000 < max(0.5, dt_100 * 5.0)
