# Phase 5 Architecture — Distributed Zero-Trust Services, Identity, RLS & Durable Saga

## 1. Service Boundaries & Topology
```
WEB/MOBILE -> API Gateway (services/gateway/main.py)
                  │  [Bearer Workload JWT: service://hub]
                  ▼
         Group Orchestrator (services/hub/main.py) ──► DurableBookingWorkflow (db/durable_saga.py)
                  │  [Per-PA Audience-Bound JWT: service://pa-u{1..4}]
      ┌───────────┼───────────┬───────────┐
      ▼           ▼           ▼           ▼
  PA-u1       PA-u2       PA-u3       PA-u4    (services/personal_agent/main.py)
      │           │           │           │
      └───────────┴─────┬─────┴───────────┘
                        ▼
        Memory Service (services/memory/main.py) ──► PostgreSQL RLS (db/migrations/0001_phase5_initial_rls.py)
                        │
                        ▼
        Cloud KMS / LocalEnvelopeKMS (kms/) + Audit Checkpoints (services/audit/main.py)
```
- **Strict Star Topology**: `PA_i <-> Hub` only. `services/personal_agent/main.py` rejects any caller whose SPIFFE subject is not `spiffe://bookit.local/hub`.
- **Database Isolation**: `DatabaseSessionManager` (`db/session.py`) binds `SET LOCAL app.current_user_id` on PostgreSQL and resets tenant context on pooled connection close. Alembic migration `0001_phase5_initial_rls` enables `FORCE ROW LEVEL SECURITY` and creates restricted role `bookit_app` (`NOSUPERUSER`, `NOBYPASSRLS`).
- **Key Management**: `BaseKMS` (`kms/base.py`), `LocalEnvelopeKMS` (`kms/local_kms.py`), `GoogleCloudKMS` (`kms/google_cloud_kms.py`), `rotate_wrapped_deks()` (`kms/key_rotation.py`), and `KeyLifecycleManager` (`kms/key_lifecycle.py`) with backup-aware crypto-shredding verification.
- **Passkey Transaction-Bound Consent**: `PasskeyConsentService` (`shared/identity/passkey.py`) binds Ed25519/WebAuthn signatures to `sha256(trip_id, itinerary_snapshot_hash, vendor_offer_id, price_amount, currency, participant_id, purpose, policy_version)`. Material price/itinerary changes invalidate prior approvals.
