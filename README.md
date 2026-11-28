# Bookit — Federated Zero-Trust Multiplayer Travel-Booking AI Agent

A privacy-preserving, multi-user AI travel planning and booking platform where **four isolated Personal Agents** (`u1`–`u4`) collaborate through a **stateless Group Orchestrator (`hub`)** to extract and reconcile preferences, search travel inventory, rank alternatives via **Nash Social Welfare**, collect **transaction-bound passkey approvals**, and execute **provider-aware booking sagas**—without ever exposing raw personal memories, medical notes, or financial rationales across agent or network boundaries.

---

## 1. Related Research Papers & Empirical Literature

Bookit's architecture is directly grounded in multi-agent orchestration, contextual privacy, memory engineering, and agentic security research:

### Multi-Agent Orchestration, Failures & Group Social Choice
1. **MAST: Multi-Agent System Failure Taxonomy** — Cemri et al., *NeurIPS 2025 Datasets and Benchmarks Track* ([arXiv:2503.13657](https://arxiv.org/abs/2503.13657))
   - Analyzed **1,642 annotated execution traces** across 7 frameworks ($\kappa = 0.88$). Task failure rates spanned **41.0%–86.7%** across evaluated frameworks (*AppWorld* 86.7%, *HyperAgent* 74.7%, *ChatDev* 66.7%, *Magentic-One* 62.0%, *MetaGPT* 60.0%, *AG2* 41.0%), driven by system design defects (**44.2%**), inter-agent misalignment (**32.35%**), and inadequate verification (**23.5%**).
   - Tightening role specs/stop rules improved ChatDev success by **+9.4 pp**, and adding an independent verifier yielded **+15.6 pp**. Because sequential stochastic steps compound ($0.95^{20} \approx 35.8\%$), Bookit replaces open-ended chat with typed Pydantic contracts, deterministic state machines, and `validate_itinerary_feasibility()`.
2. **GroupTravelBench & MIND** (*ICLR 2026 Workshop*)
   - **650 multi-party tasks** (2–6 travelers, ~338,000 POIs across 155 cities, 3,718 profiles). Strict plan validity for frontier LLMs drops below **12%** (vs **>97%** on single-user TravelPlanner paired with symbolic solvers), and ~**37%** of multi-agent failures stem from stale or inconsistent state.
   - Bookit adopts the 4-tier preference hierarchy (`must`, `prefer`, `avoid`, `reject`) evaluated locally inside each Personal Agent and aggregated via deterministic **Nash Social Welfare** ($\text{NSW}(x) = (\prod_{i=1}^N u_i(x))^{1/N}$) + **Least-Misery** tie-breaking.

### Internal Channel Leakage, Topology & Contextual Privacy
3. **Multi-Agent Channel Leakage** ([arXiv:2602.11510](https://arxiv.org/html/2602.11510) / [PDF](https://arxiv.org/pdf/2602.11510v1))
   - Multi-agent setups lowered per-channel final-output leakage (**27.2%** vs **43.2%** in single-agent mode), but introduced unmonitored internal channels (inter-agent messages and shared memory), raising **total system exposure to 68.9%** (**1.6×** increase).
   - **Bookit Mitigation**: Enforces a 7-channel firewall (`gate/firewall.py`), metadata-only hash-chained audit logs (`AuditLog`), and KMS-anchored checkpoints.
4. **Topology-Aware Memory Leakage** ([arXiv:2512.04668](https://arxiv.org/html/2512.04668v3))
   - Demonstrates that communication graph structure shapes the memory leakage surface and recommends topology-aware access controls.
   - **Bookit Mitigation**: Strict **Hub-and-Spoke** star topology (`PA_i <-> Hub` only); `services/personal_agent/main.py` and `hub/transport.py` reject any `PA <-> PA` communication.
5. **Orchestrated / Mediated Memory Design** ([arXiv:2602.06052](https://arxiv.org/pdf/2602.06052))
   - Contrasts private-only memory, shared-workspace pools, and explicit controller-mediated memory access.
   - **Bookit Mitigation**: Implements controller-mediated orchestration where the controller (`hub`) **never holds raw memory** and receives only gated `PreferenceProposal` capsules and blinded `[0, 1]` utility scores.
6. **MAGPIE: Contextual Privacy in Collaborative Tasks** ([arXiv:2512.16310](https://arxiv.org/pdf/2512.16310))
   - Studies collaborative tasks where private data is necessary for task completion (e.g., dietary/mobility/budget constraints) but must be minimized.
   - **Bookit Mitigation**: `Disclosure` levels `L0_NONE < L1_FEASIBILITY < L2_BUCKET < L3_EXACT` modulated by `SocialContext` (`FAMILY`, `FRIENDS`, `COLLEAGUES`).
7. **Sequential Composition & Probing Attacks** ([arXiv:2603.05520](https://arxiv.org/pdf/2603.05520))
   - Shows that heuristic filtering and sanitization lack formal guarantees against sequential composition (e.g., repeated feasibility queries binary-searching a private budget; multi-turn leakage compounding up to **3×** across 6 turns).
   - **Bookit Mitigation**: `PrivacyBudgetLedger` (`gate/budget.py`) enforces per-field query budgets, sticky answer caching, and adaptive binary-search bracketing detection.

### Memory Systems, Side Channels & Prompt Injection Defenses
8. **Memory Frameworks & Token Scaling (LoCoMo / LongMemEval / Mem0 / Zep)**
   - **Mem0** ([arXiv:2504.19413](https://arxiv.org/abs/2504.19413)) reports >90% token reduction and 91% lower p95 latency (~6,900 tokens/query vs **26,000-token** LoCoMo histories). **Zep / Graphiti** ([arXiv:2501.13956](https://arxiv.org/abs/2501.13956)) introduces bi-temporal validity windows (94.8% Deep Memory Retrieval, vendor-reported).
   - In a 4-traveler, 6-round LoCoMo simulation, Bookit's federated scoped retrieval + blinded scoring reduces analytical volume from **3,303,750 tokens** (centralized) and **741,600 tokens** (peer-to-peer chat) down to **65,760 tokens** (**98.01%** and **91.13%** reductions).
9. **Multi-Tenant Retrieval Bleed & Privacy Benchmarks (*PrivacyLens*, *ConfAIde*, *PrivacyTrace*)**
   - Ungated shared vector stores leaked cross-tenant data on **62%–80%** of relevance queries; deterministic ABAC reduced Cross-Tenant Leakage Rate (**CTLR**) to **0.0%** at **2.2×** Precision@5.
   - **Bookit Mitigation**: Per-user AES-256-GCM encrypted SQLite/PostgreSQL RLS vaults, encrypted embeddings decrypted only temporarily inside the PA runtime (`memory/semantic_retrieval.py`), and `OutboundModelPolicy` (`ai/runtime/outbound_policy.py`) governing external Gemini calls.
10. **KV-Cache Side Channels & Dual-Firewall Injection Defenses (*PROMPTPEEK*, *FlowSeal*, *CaMeL*, *OWASP Agentic Top 10 2026*)**
    - **PROMPTPEEK (NDSS 2025)**: Demonstrated **95%–99%** prompt reconstruction via shared vLLM/SGLang KV-cache timing side channels (mitigated in cloud prod via Confidential Compute / NVIDIA H100 CC <5% overhead).
    - **Minimizer + Sanitizer Firewalls & FlowSeal**: Dual firewalls match CaMeL's **0.00% Attack Success Rate** at higher benign utility (**58.41%–67.68%**), while FlowSeal `DATA_ONLY` tainting cuts Collaborative Workspace Lure leaks from **52.2%** to **0.5%**.
    - **Obsidian Security 2025 Report**: 90% of deployed agents carry ~10× more privilege than required. Bookit enforces **OWASP ASI01–ASI10** controls via `QuarantinedVendorParser`, `ChannelFirewall`, SPIFFE workload JWTs, RFC 8693 OBO token exchange, and transaction-bound WebAuthn passkey consent.

---

## 2. System Architecture (Phases 1–6)

```
[React/TS/Tailwind UI (frontend/src/App.tsx)] — 8-Page Multiplayer Workspace
        │  HTTPS / WebAuthn Passkey + Transaction-Bound Consent
        ▼
[API Gateway (services/gateway/main.py)] — CORS, Rate Limit, Passkey Auth
        │  Bearer Workload JWT (service://hub, aud/scope/jti replay protection)
        ▼
[Group Orchestrator (services/hub/main.py)] ──► [TravelSearchService + QuarantinedParser]
        │                                              │
        │  Star Topology: PA_i <-> Hub ONLY            ▼
        ├──► [PA-u1..u4 (services/personal_agent)]    [Duffel Flights/Stays + Mock Ecosystem]
        │       ├── ModelGateway -> GeminiText/Embeddings + Deterministic Fallback
        │       ├── SemanticMemoryRetriever (Encrypted at rest -> Temp in-PA decrypt)
        │       └── Deterministic Disclosure Gate (L0-L3 + HMAC Stamp + AuditLog)
        │
        ▼
[LiveBookingSaga (travel/booking/live_saga.py)] + [DurableBookingWorkflow (Outbox)]
  ├── Revalidate Flight Offer + Final Stay Quote
  ├── Verify 4-of-4 Passkey Consent + Separate Payer Authorization
  └── Hold-First (if supported) OR Instant Order (after consent) -> Reconcile -> Compensate
```

---

## 3. Repository Structure

```text
bookit/
├── AGENTS.md                        # Architectural invariants & security rules
├── pyproject.toml                   # Python 3.11+ project & pytest config
├── alembic.ini                      # Alembic migration configuration
├── Dockerfile & docker-compose.yml  # Local multi-container deployment profile
├── infra/gcp_staging/main.tf        # GCP staging Terraform (Cloud KMS, Secret Manager, IAM)
├── contracts/models.py              # Single-source-of-truth Pydantic v2 schemas
├── vault/                           # Phase 1: AES-256-GCM envelope vault, LockStates, ABAC
├── gate/                            # Phase 1 & 3: L0-L3 gate, policy.rego, capabilities, budget, firewall, receipts
├── pa/                              # Phase 1, 2 & 4: PersonalAgent + Gemini intelligence & fallback
├── hub/                             # Phase 2: Stateless GroupOrchestrator, Ed25519 A2A cards, transport
├── negotiation/                     # Phase 2: Physical/temporal validator & Nash Social Welfare solver
├── integrations/                    # Phase 2 & 3: Mock vendors, QuarantinedVendorParser, BookingSaga
├── ai/                              # Phase 4: Provider-agnostic AI layer, Gemini adapters, OutboundPolicy, benchmarks
├── memory/                          # Phase 4: Versioned encrypted embeddings, migrations, retention, semantic retrieval
├── kms/                             # Phase 5: BaseKMS, LocalEnvelopeKMS, GoogleCloudKMS, rotation, lifecycle
├── db/                              # Phase 5: SQLAlchemy ORM (16 tables), PostgreSQL RLS migration, DurableBookingWorkflow
├── shared/                          # Phase 5 & 6: SPIFFE/JWT workload auth, RFC 8693 OBO, WebAuthn Passkey, OTEL redaction
├── services/                        # Phase 5: Independent FastAPI apps (gateway, hub, personal_agent, policy, memory, audit)
├── travel/                          # Phase 6: Duffel Flights/Stays adapters, mock ecosystem, Top-3 builder, LiveBookingSaga
├── frontend/                        # Phase 6: React + TypeScript + Tailwind CSS 8-page multiplayer UI
├── evals/personas.yaml              # 4 synthetic travelers (u1-u4) with CANARY-* secrets
├── docs/                            # Phase 1-6 architecture, security, evaluation & readiness reports
└── tests/                           # 47-test suite across Phases 1-6 + R1-R7 red-team + 16 E2E scenarios
```

---

## 4. Environment, Setup & Verification

### Verified Local Environment
- **OS**: Windows (PowerShell)
- **Python**: `3.12.10` (`>=3.11` required)
- **Node.js**: `v26.7.0` (`frontend/` Vite + React + TypeScript + Tailwind CSS)

### Backend Setup & Test Run
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e . pytest
.\.venv\Scripts\python.exe -m pytest -v
```
**Observed Test Output**: `47 passed in 10.97s` (covers Phase 1 vault/gate/canaries, Phase 2 A2A/NSW/saga, Phase 3 R1–R7 red-team, Phase 4 Gemini/embeddings/privacy/fallback, Phase 5 distributed ASGI/KMS/RLS/passkey/durable outbox, and Phase 6 16 E2E scenarios + Duffel `MockTransport` + OTEL redaction + 2/4/8/16 group scaling).

### Frontend Setup & Production Build
```powershell
cd frontend
npm install
npm run build
```
**Observed Build Output**: `✓ 33 modules transformed`, `dist/assets/index-WsAg17fh.css (18.06 kB)`, `dist/assets/index-BqHrWIaz.js (167.80 kB)`, `✓ built in 1.34s`.

### Honest Scope & Live Readiness Notes
- **Implemented & Tested Locally**: All 6 phases of Python services, security gates, 16 E2E scenarios, Duffel HTTP adapters (via `httpx.MockTransport`), SQLite dev persistence, and frontend production build.
- **Not Yet Verified Live**: Live Duffel API calls (requires `DUFFEL_ACCESS_TOKEN`), live Gemini API calls (requires `GEMINI_API_KEY`; deterministic fallback verified), and live PostgreSQL 16 `FORCE ROW LEVEL SECURITY` / Docker Compose execution (Docker Engine not installed on local Windows host).
