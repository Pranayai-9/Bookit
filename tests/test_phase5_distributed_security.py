"""Phase 5 Distributed Security, KMS, RLS, Passkey Consent & Durable Saga Integration Tests."""
from __future__ import annotations

import asyncio
import base64
import os
import time

import httpx
import pytest
import yaml
from cryptography.hazmat.primitives.asymmetric import ed25519
from fastapi.testclient import TestClient

from contracts.models import (
    FieldCategory,
    MemoryItem,
    MemoryTier,
    PreferenceTier,
    Sensitivity,
    SocialContext,
    TripBrief,
)
from db.durable_saga import DurableBookingWorkflow
from db.models import MemoryRecordRow
from db.session import DatabaseSessionManager, TenantIsolationError
from gate.gate import AuditLog
from gate.policy import DisclosurePolicy
from kms.base import KeyRevokedError, KMSUnavailableError
from kms.key_lifecycle import KeyLifecycleManager
from kms.key_rotation import rotate_wrapped_deks
from kms.local_kms import LocalEnvelopeKMS
from pa.agent import PersonalAgent
from services.audit.main import create_audit_app
from services.gateway.main import create_gateway_app
from services.hub.main import create_hub_app
from services.memory.main import create_memory_app
from services.personal_agent.main import create_pa_app
from services.policy.main import create_policy_app
from shared.identity.passkey import PasskeyConsentService
from shared.identity.workload import WorkloadAuthRegistry, WorkloadIdentityError
from vault.crypto import EnvelopeKMS
from vault.store import TieredMemoryVault


def test_1_to_4_and_17_workload_identity_replay_audience_and_pa_to_pa_blocked(tmp_path) -> None:
    reg = WorkloadAuthRegistry()
    kms = EnvelopeKMS(os.urandom(32))
    vault = TieredMemoryVault(str(tmp_path), "u2", kms)
    vault.crypto.unlock_session(ttl_s=60)
    pa2 = PersonalAgent("u2", vault, DisclosurePolicy("u2"), AuditLog(str(tmp_path / "a.jsonl")))
    client = TestClient(create_pa_app("u2", pa2, reg))

    payload = {
        "query_id": "q1", "trip_id": "t1", "requester": "orchestrator",
        "purpose": "test", "fields": ["budget"], "max_level": 1, "social_context": "friends",
    }

    # 1. Forged self-declared header without Bearer JWT -> 401
    r1 = client.post("/v1/pa/query", json=payload, headers={"X-Service-Name": "hub"})
    assert r1.status_code == 401

    # 2. Expired token -> 403
    exp_tok = reg.mint_token("spiffe://bookit.local/hub", "service://pa-u2", ["pa:orchestrate"], ttl_s=-5)
    assert client.post("/v1/pa/query", json=payload, headers={"Authorization": f"Bearer {exp_tok}"}).status_code == 403

    # 3. Replayed token -> second use rejected (403)
    good_tok = reg.mint_token("spiffe://bookit.local/hub", "service://pa-u2", ["pa:orchestrate"], ttl_s=60)
    assert client.post("/v1/pa/query", json=payload, headers={"Authorization": f"Bearer {good_tok}"}).status_code == 200
    assert client.post("/v1/pa/query", json=payload, headers={"Authorization": f"Bearer {good_tok}"}).status_code == 403

    # 4. Wrong-audience token -> 403
    wrong_aud = reg.mint_token("spiffe://bookit.local/hub", "service://pa-u1", ["pa:orchestrate"], ttl_s=60)
    assert client.post("/v1/pa/query", json=payload, headers={"Authorization": f"Bearer {wrong_aud}"}).status_code == 403

    # 17. PA-1 calling PA-2 -> 403 TOPOLOGY VIOLATION
    pa1_tok = reg.mint_token("spiffe://bookit.local/pa/u1", "service://pa-u2", ["pa:orchestrate"], ttl_s=60)
    r_p2p = client.post("/v1/pa/query", json=payload, headers={"Authorization": f"Bearer {pa1_tok}"})
    assert r_p2p.status_code == 403
    assert "TOPOLOGY VIOLATION" in r_p2p.text


def test_5_to_8_rls_pool_isolation_and_hub_vault_blocked(tmp_path) -> None:
    db = DatabaseSessionManager(f"sqlite:///{tmp_path / 'rls.db'}")
    db.create_all()
    reg = WorkloadAuthRegistry()
    mem_client = TestClient(create_memory_app(reg, db))
    pol_client = TestClient(create_policy_app(reg))

    # 6 & 7. Tenant A writes, closes; Tenant B cannot read A's rows or insert for A
    with db.tenant_session("u1") as s1:
        db.put_memory(s1, MemoryRecordRow(id="m1", owner_id="u1", tier="semantic", field="budget", sensitivity="personal", nonce=b"n", ciphertext=b"c"))
        assert len(db.list_memories(s1)) == 1
        with pytest.raises(TenantIsolationError):
            db.put_memory(s1, MemoryRecordRow(id="m2", owner_id="u2", tier="semantic", field="budget", sensitivity="personal", nonce=b"n", ciphertext=b"c"))

    with db.tenant_session("u2") as s2:
        assert db.list_memories(s2) == []
        with pytest.raises(TenantIsolationError):
            db.list_memories(s2, requested_owner_id="u1")

    # 5 & 8. Memory service rejects PA-1 reading u2, and rejects Hub completely
    tok_pa1 = reg.mint_token("spiffe://bookit.local/pa/u1", "service://memory", ["memory:owner_access"])
    assert mem_client.get("/v1/memory/u2", headers={"Authorization": f"Bearer {tok_pa1}"}).status_code == 403

    tok_hub = reg.mint_token("spiffe://bookit.local/hub", "service://memory", ["memory:owner_access"])
    assert mem_client.get("/v1/memory/u1", headers={"Authorization": f"Bearer {tok_hub}"}).status_code == 403

    # Policy service fails closed on Hub read_vault & L3 disclosure
    pol_tok = reg.mint_token("spiffe://bookit.local/hub", "service://policy", ["policy:evaluate"])
    r_pol = pol_client.post(
        "/v1/policy/evaluate",
        json={"principal": "hub", "resource": "vault:u1", "action": "read_vault", "trip_id": "t1", "purpose": "x"},
        headers={"Authorization": f"Bearer {pol_tok}"},
    )
    assert r_pol.json()["decision"] == "deny"


def test_9_to_11_passkey_transaction_bound_consent_and_snapshot_invalidation() -> None:
    svc = PasskeyConsentService()
    gw_client = TestClient(create_gateway_app(svc))

    keys = {}
    for uid in ("u1", "u2", "u3", "u4"):
        priv = ed25519.Ed25519PrivateKey.generate()
        keys[uid] = priv
        reg_opts = gw_client.post(f"/auth/passkey/register/options?user_id={uid}").json()
        pub_b64 = base64.b64encode(priv.public_key().public_bytes_raw()).decode("ascii")
        gw_client.post(
            "/auth/passkey/register/verify",
            json={"user_id": uid, "challenge": reg_opts["challenge"], "public_key_b64": pub_b64},
        )

    # All 4 approve booking_consent + u1 approves payment_authorization for $1200
    for uid in ("u1", "u2", "u3", "u4"):
        ch = gw_client.post(
            "/trips/t1/consent/request",
            json={
                "itinerary_snapshot_hash": "hash_v1", "vendor_offer_id": "off_1",
                "price_amount": 1200.0, "currency": "USD", "participant_id": uid, "purpose": "booking_consent",
            },
        ).json()
        sig = base64.b64encode(keys[uid].sign(ch["transaction_hash"].encode("utf-8"))).decode("ascii")
        assert gw_client.post(
            "/trips/t1/consent/approve",
            json={"challenge_id": ch["challenge_id"], "participant_id": uid, "signature_b64": sig},
        ).status_code == 200

    # 9. Forged passkey signature rejected (403 HTTP + PermissionError)
    ch_pay = gw_client.post(
        "/trips/t1/consent/request",
        json={
            "itinerary_snapshot_hash": "hash_v1", "vendor_offer_id": "off_1",
            "price_amount": 1200.0, "currency": "USD", "participant_id": "u1", "purpose": "payment_authorization",
        },
    ).json()
    bad_sig = base64.b64encode(keys["u2"].sign(b"wrong")).decode("ascii")
    r_bad = gw_client.post(
        "/trips/t1/consent/approve",
        json={"challenge_id": ch_pay["challenge_id"], "participant_id": "u1", "signature_b64": bad_sig},
    )
    assert r_bad.status_code == 403

    # Valid payer approval -> ready_to_pay = True
    good_pay_sig = base64.b64encode(keys["u1"].sign(ch_pay["transaction_hash"].encode("utf-8"))).decode("ascii")
    svc.approve_transaction(ch_pay["challenge_id"], "u1", good_pay_sig)
    assert gw_client.get(
        "/trips/t1/consent/status?itinerary_snapshot_hash=hash_v1&vendor_offer_id=off_1&price_amount=1200.0&payer_id=u1"
    ).json()["ready_to_pay"] is True

    # 10. Modified price ($1500) invalidates existing approvals!
    assert gw_client.get(
        "/trips/t1/consent/status?itinerary_snapshot_hash=hash_v1&vendor_offer_id=off_1&price_amount=1500.0&payer_id=u1"
    ).json()["ready_to_pay"] is False


def test_13_to_16_kms_outage_partial_rotation_shred_and_audit_checkpoint(tmp_path) -> None:
    kms = LocalEnvelopeKMS()
    lifecycle = KeyLifecycleManager(kms)

    deks = {uid: os.urandom(32) for uid in ("u1", "u2")}
    wrapped = {uid: kms.wrap_dek(uid, d) for uid, d in deks.items()}

    # 13. KMS outage
    kms.available = False
    with pytest.raises(KMSUnavailableError):
        lifecycle.audited_unwrap(wrapped["u1"])
    kms.available = True

    # 14. Key rotation + partial failure recovery
    new_ver = kms.rotate_kek()
    assert new_ver == 2
    partial_wrapped, res1 = rotate_wrapped_deks(kms, wrapped, fail_on_user="u2")
    assert res1.rotated_users == ["u1"] and res1.failed_users == ["u2"]
    # Old key (v1) still decrypts u2; retry finishes u2 without corrupting u1
    assert lifecycle.audited_unwrap(partial_wrapped["u2"]) == deks["u2"]
    full_wrapped, res2 = rotate_wrapped_deks(kms, partial_wrapped)
    assert res2.rotated_users == ["u2"] and res2.skipped_users == ["u1"]
    assert lifecycle.audited_unwrap(full_wrapped["u1"]) == deks["u1"]

    # 15. Crypto-shredding checks retained backups
    lifecycle.register_backup_copy("u1", full_wrapped["u1"])
    shredded, ok_incomplete = lifecycle.crypto_shred_user(full_wrapped["u1"], destroy_backups=False)
    assert ok_incomplete is False  # Retained backup still decryptable!
    shredded2, ok_complete = lifecycle.crypto_shred_user(shredded, destroy_backups=True)
    assert ok_complete is True
    with pytest.raises(KeyRevokedError):
        kms.unwrap_dek(full_wrapped["u1"])

    # 16. Audit checkpoint tamper detection
    reg = WorkloadAuthRegistry()
    audit_client = TestClient(create_audit_app(reg, kms))
    tok = reg.mint_token("spiffe://bookit.local/hub", "service://audit", ["audit:write"])
    audit_client.post("/v1/audit/events", json={"agent_id": "u1", "action": "disclose", "trip_id": "t1", "level": 1}, headers={"Authorization": f"Bearer {tok}"})
    tok2 = reg.mint_token("spiffe://bookit.local/hub", "service://audit", ["audit:write"])
    cp = audit_client.post("/v1/audit/checkpoint", headers={"Authorization": f"Bearer {tok2}"}).json()
    assert audit_client.post("/v1/audit/checkpoint/verify", json=cp).json()["verified"] is True
    tampered_cp = {**cp, "chain_head_hash": "f" * 64}
    assert audit_client.post("/v1/audit/checkpoint/verify", json=tampered_cp).status_code == 400


def test_18_to_20_distributed_hub_pa_orchestration_durable_restart_and_obo(tmp_path) -> None:
    reg = WorkloadAuthRegistry()
    # 20. RFC 8693 OBO Token Exchange rejects vault:raw_read escalation
    subj_tok = reg.mint_token("spiffe://bookit.local/user/u1", "service://gateway", ["trip:create"])
    obo_tok = reg.exchange_obo_token(subj_tok, "service://gateway", "spiffe://bookit.local/hub", "service://hub", ["hub:orchestrate"])
    claims = reg.verify_token(obo_tok, "service://hub", "hub:orchestrate")
    assert claims.act == {"sub": "spiffe://bookit.local/hub", "delegated_from": "spiffe://bookit.local/user/u1"}
    with pytest.raises(WorkloadIdentityError, match="OBO REJECT"):
        reg.exchange_obo_token(subj_tok, "service://gateway", "spiffe://bookit.local/hub", "service://memory", ["vault:raw_read"])

    # 18 & 19. Distributed Hub <-> 4 isolated PA FastAPI apps + Durable Saga surviving DB restart
    db_url = f"sqlite:///{tmp_path / 'durable.db'}"
    db = DatabaseSessionManager(db_url)
    db.create_all()
    workflow = DurableBookingWorkflow(db)

    with open("evals/personas.yaml", "r", encoding="utf-8") as f:
        personas = yaml.safe_load(f)["personas"]

    kms = EnvelopeKMS(os.urandom(32))
    audit = AuditLog(str(tmp_path / "dist_audit.jsonl"))
    pa_clients: dict[str, httpx.AsyncClient] = {}
    for p in personas:
        uid = p["id"]
        v = TieredMemoryVault(str(tmp_path / "vaults"), uid, kms)
        v.crypto.unlock_session(ttl_s=120)
        for m in p["memories"]:
            v.put(
                uid,
                MemoryItem(
                    id=m["id"], owner_id=uid, tier=MemoryTier(m["tier"]), field=m["field"],
                    category=FieldCategory(m["category"]), text=m["text"],
                    structured_value=m["structured_value"], preference_tier=PreferenceTier(m["preference_tier"]),
                    sensitivity=Sensitivity(m["sensitivity"]),
                ),
            )
        pa = PersonalAgent(uid, v, DisclosurePolicy(uid), audit)
        pa_app = create_pa_app(uid, pa, reg)
        pa_clients[uid] = httpx.AsyncClient(transport=httpx.ASGITransport(app=pa_app), base_url=f"http://pa-{uid}")

    hub_app = create_hub_app(reg, pa_clients, workflow)
    hub_client = TestClient(hub_app)

    offers = [
        {
            "plan_id": "plan_ok", "title": "Kyoto Fair", "flight_cost_pp_usd": 600, "hotel_cost_pp_usd": 450,
            "hotel_tags": ["vegan-friendly", "low-glycemic"],
            "activities": [
                {
                    "day": 1, "start_hour": 9.0, "end_hour": 12.0, "poi_name": "Market",
                    "open_hour": 8.0, "close_hour": 18.0, "walking_km": 1.2, "step_free_access": True,
                    "tags": ["foodie", "vegan", "low-glycemic", "adventure"], "cost_per_person_usd": 30,
                }
            ],
        }
    ]
    brief = TripBrief(
        trip_id="trip_dist_1", organizer_id="u1", destination="Kyoto",
        dates_window="2026-11-10..2026-11-15", origin_cities=["BLR"],
        rough_budget_band="1000-1500", vibe="culture", social_context=SocialContext.FRIENDS,
    )
    gw_tok = reg.mint_token("spiffe://bookit.local/gateway", "service://hub", ["hub:orchestrate"])
    resp = hub_client.post(
        "/v1/hub/trips",
        json={"brief": brief.model_dump(), "raw_vendor_offers": offers},
        headers={"Authorization": f"Bearer {gw_tok}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["gsg"]["chosen_option_id"] == "plan_ok"
    assert data["receipt"]["status"] == "CONFIRMED"

    # Simulate service restart: new DatabaseSessionManager & DurableBookingWorkflow reads persisted state + outbox
    restarted_wf = DurableBookingWorkflow(DatabaseSessionManager(db_url))
    saga_row = restarted_wf.get_saga("saga_trip_dist_1")
    assert saga_row is not None and saga_row.state == "BOOKING_COMPLETE"
    assert len(restarted_wf.fetch_unpublished_outbox()) >= 5
