# Phase 5 Security & Deployment Report

## 1. Security Controls Verified
- **Workload Identity & RFC 8693 OBO**: Short-lived JWTs with `aud`, `scope`, `exp`, and `jti` replay tracking (`shared/identity/workload.py`). Self-declared `X-Service-Name` headers are rejected (`401`). OBO exchange forbids `vault:raw_read` scope escalation.
- **Policy Enforcement & Audit Checkpoints**: `services/policy/main.py` fails closed (`deny`) on Hub vault reads, missing capabilities, or unverified hold/payment requests. `services/audit/main.py` signs hash-chain heads with KMS-backed checkpoint signatures.
- **Durable Workflow**: `DurableBookingWorkflow` (`db/durable_saga.py`) persists saga states and transactional outbox events in SQLAlchemy, surviving process/service restarts.

## 2. Deployment Profiles & Environment Honesty
- **Profile A (Local Dev)**: `Dockerfile` + `docker-compose.yml` (isolated `public_net`, `internal_net`, `pa_mesh` networks). *Note: Docker Engine is not installed on this local Windows host, so multi-service HTTP/ASGI integration was verified via `TestClient` + `httpx.ASGITransport` across all 4 PA FastAPI apps, Hub, Gateway, Memory, Policy, and Audit apps.*
- **Profile B (GCP Staging)**: `infra/gcp_staging/main.tf` defines Cloud KMS key ring/rotation, Secret Manager, and least-privilege `hub_sa` / `pa_sa` service accounts (not applied).
- **Database**: PostgreSQL RLS DDL is defined in `db/migrations/versions/0001_phase5_initial_rls.py`; local tests ran against the SQLite dev adapter (`DatabaseSessionManager`), so live PostgreSQL `FORCE ROW LEVEL SECURITY` execution should be verified against a running Postgres 16 container in CI/staging before production launch.
