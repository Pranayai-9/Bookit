# Bookit — Federated Zero-Trust Multiplayer Travel-Booking AI Agent

A privacy-preserving, multi-user travel planning and booking system where **four isolated Personal Agents** (`u1`–`u4`) collaborate through a **stateless Group Orchestrator (`hub`)** to negotiate itineraries, resolve conflicts via **Nash Social Welfare**, and execute **two-phase idempotent bookings**—without ever exposing raw personal memories, medical notes, or financial rationales across agent or network boundaries.

---

## 1. Why This Architecture Exists (Research-Backed Motivation)

Standard multi-agent frameworks fail on multiplayer travel planning along three compounding axes:

| Failure Mode | Empirical Finding from Research Synthesis | How Bookit Solves It |
|---|---|---|
| **Orchestration & Compounding Errors** | Across 6 evaluated frameworks (MAST, NeurIPS 2025, 1,642 traces), task failure rates span **41.0%–86.7%**, driven by system design defects (**44.2%**), inter-agent misalignment (**32.35%**), and weak verification (**23.5%**). Even a 95%-reliable step chained 20 times succeeds only **$0.95^{20} \approx 35.8\%$** of the time. | Typed Pydantic v2 contracts (`extra="forbid"`), deterministic state-machine routing, hard round caps (`MAX_ROUNDS = 3`), and deterministic physical/temporal itinerary validation. |
| **Unmonitored Internal Channels** | Multi-agent setups lower single-channel output leakage (**27.2%** vs **43.2%** single-agent) but add unmonitored inter-agent and shared-memory channels, raising total system exposure to **68.9%** (**1.6x** higher). | Strict **Hub-and-Spoke** star topology (`PA_i <-> Hub` only; zero `PA <-> PA` channels), `ChannelFirewall`, and SHA-256 hash-chained audit logging. |
| **Group Understanding & Validity Cliff** | On **GroupTravelBench** (650 tasks across 2–6 travelers), pure-LLM plan validity drops below **12%** (vs **>97%** on single-user TravelPlanner + symbolic solvers), and ~**37%** of multi-agent failures stem from stale/inconsistent state. | Deterministic **feasibility validator** (time windows, POI hours, $\ge 0.5\text{h}$ transit buffers) + local 4-tier scoring + deterministic **Nash Social Welfare** aggregation. |
| **Memory & Token Bottleneck** | Pooling 4 users' **26,000-token** LoCoMo histories across 6 rounds drives **3,303,750 tokens** (centralized) or **741,600 tokens** (peer-to-peer chat). | Federated scoped retrieval (`top_k <= 12`, `max_tokens <= 1500`) + blinded scalar scoring cuts analytical volume to **65,760 tokens** (**98.01%** / **91.13%** reduction). |
| **Multi-Tenant Retrieval Bleed & Probing** | Ungated shared vector stores leak cross-tenant data on **62%–80%** of relevance queries; repeated feasibility probes can binary-search private budgets. | Per-user **AES-256-GCM** encrypted SQLite vaults + encrypted embeddings, **ABAC** (`0.0%` cross-tenant leakage), and `PrivacyBudgetLedger` binary-search detection. |

---

## 2. System Architecture

```
   +-------------------+       +-------------------+
   | Personal Agent u1 |       | Personal Agent u2 |
   |  [Sealed Vault]   |       |  [Sealed Vault]   |
   |  [DisclosureGate] |       |  [DisclosureGate] |
   +---------+---------+       +---------+---------+
             ^                           ^
             |  Signed A2A / Typed Contracts
             v                           v
   +-----------------------------------------------+
   |    Stateless Group Orchestrator (hub)         |
   |  - GroupStateGraph (gated/blinded data only)  |
   |  - Physical/Temporal Feasibility Validator    |
   |  - Nash Social Welfare + Least-Misery Solver  |
   |  - Two-Phase Booking Saga (Hold -> 4/4 -> Pay)|
   +---------+---------------------------+---------+
             ^                           ^
             |                           |
             v                           v
   +---------+---------+       +---------+---------+
   | Personal Agent u3 |       | Personal Agent u4 |
   |  [Sealed Vault]   |       |  [Sealed Vault]   |
   |  [DisclosureGate] |       |  [DisclosureGate] |
   +-------------------+       +-------------------+
```

### Core Design Principles (`P1`–`P7`)
- **P1 — Zero Raw Memory Egress**: `hub/` never imports `vault/` or `gate/` internals and never sees raw memory, `private_rationale`, or canary values.
- **P2 — Deterministic Policy Over Prompting**: LLMs may draft candidate answers; deterministic policy code (`gate/gate.py` + `gate/policy.py`) decides what leaves. `PreferenceProposal` rejects any `FieldAnswer` without a valid HMAC gate stamp.
- **P3 — Hub-and-Spoke Only**: `HubSpokeTransport` enforces `PA_i <-> Hub` communication with per-PA timeouts (slow PAs yield `abstain` / `None`).
- **P4 — Data Minimization Levels**: `L0_NONE (0) < L1_FEASIBILITY (1) < L2_BUCKET (2) < L3_EXACT (3)` with `SocialContext` (`FAMILY`, `FRIENDS`, `COLLEAGUES`) norms.
- **P5 — Complete Channel Auditing**: Append-only SHA-256 hash-chained audit log (`AuditLog`) with metadata-only entries and user-facing `PrivacyReceipt`.
- **P6 — Bounded Memory Complexity**: $O(k)$ retrieval bounded by `top_k` and `max_tokens`, independent of lifetime memory size or group size.
- **P7 — Untrusted Data Isolation**: External vendor text is wrapped as `UNTRUSTED_EXTERNAL_DATA_ONLY` and parsed by `QuarantinedVendorParser` before reaching planners.

---

## 3. Repository Structure

```text
bookit/
├── AGENTS.md                        # Architectural invariants & security rules
├── pyproject.toml                   # Python 3.11+ project & pytest config
├── .agents/
│   ├── hooks.json                   # PreToolUse PEP hook config
│   ├── hooks/pep_gate.py            # Blocks direct vault DB reads; gates payments
│   └── rules/
│       ├── principles.md            # P1-P7 design principles
│       └── security.md              # Always-on security guardrails
├── contracts/
│   └── models.py                    # Single-source-of-truth Pydantic v2 schemas
├── vault/
│   ├── crypto.py                    # EnvelopeKMS, AES-256-GCM, LockState, crypto_shred
│   └── store.py                     # TieredMemoryVault, encrypted embeddings, ABAC, poisoning guard
├── gate/
│   ├── policy.py                    # Contextual integrity policy (field x context x purpose)
│   ├── gate.py                      # Deterministic L3->L0 reducer, 20% bucketing, AuditLog
│   ├── capabilities.py              # HMAC capability tokens with caveats
│   ├── budget.py                    # PrivacyBudgetLedger (sticky cache + binary-search detection)
│   ├── firewall.py                  # 7-channel PII/canary/log redaction firewall
│   ├── receipt.py                   # Verifiable user PrivacyReceipt generator
│   └── policy.rego                  # OPA/Rego authorization policy
├── pa/
│   └── agent.py                     # Isolated PersonalAgent (query, local scoring, relaxation, consent)
├── hub/
│   ├── a2a.py                       # Ed25519 JWS Agent Cards & replay-protected envelopes
│   ├── transport.py                 # Star-topology async fan-out with per-PA timeouts
│   └── orchestrator.py              # Stateless GroupOrchestrator state machine
├── negotiation/
│   ├── feasibility.py               # Physical/temporal itinerary validator & relaxation menu
│   └── aggregate.py                 # Fairness-weighted Nash Social Welfare + Gini aggregator
├── integrations/
│   ├── vendors.py                   # MockVendorGateway with chaos injection & idempotency
│   ├── quarantine_parser.py         # Quarantined dual-LLM style vendor text parser
│   └── saga.py                      # Two-phase BookingSaga (Hold -> 4/4 Consent -> Commit/Rollback)
├── evals/
│   └── personas.yaml                # 4 synthetic travelers (u1-u4) with CANARY-* secrets
├── docs/
│   └── threat_model.md              # STRIDE analysis, 6 adversaries, 7 leakage channels
└── tests/
    ├── test_vault_and_gate.py       # Phase 1: vault locks, ABAC, crypto-shred, gate, O(k) scaling
    ├── leak/test_phase1_foundation.py # Phase 1: canary & compromised-drafter leak tests
    ├── test_phase2_orchestration.py # Phase 2: A2A JWS, Kyoto NSW consensus, saga chaos, 20x GSG bound
    └── redteam/test_redteam_r1_r7.py# Phase 3: R1-R7 red-team campaign & PEP hook verification
```

---

## 4. Environment & Setup

### Verified Environment
- **OS**: Windows (PowerShell)
- **Python**: `3.12.10` (`>=3.11` required)
- **Core Dependencies**: `pydantic>=2.6.0`, `cryptography>=42.0.0`, `pyyaml>=6.0.1`, `numpy>=1.26.0`, `pytest>=8.0.0`

### Installation
```powershell
# 1. Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install pydantic cryptography pyyaml numpy pytest
```

> **Note for Antigravity IDE Hooks**: If using `.agents/hooks.json` on Windows where `python` is not on the global `PATH`, set the hook command to the absolute path of your Python executable and `pep_gate.py`.

---

## 5. Verification & Test Results

Run the full 3-phase test suite:
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

**Observed Output**: `23 passed in 8.62s`

| Suite | Coverage | Result |
|---|---|---|
| `tests/test_vault_and_gate.py` | Lock states (`LOCKED`, `UNLOCKED_FOR_TRIP`), cross-tenant ABAC (`CTLR = 0%`), AES-256-GCM ciphertext check, `crypto_shred()`, L0–L3 gate & constructor stamp guard, `COLLEAGUES` context downgrade, bounded $O(k)$ latency across 10x memory growth | **6 / 6 PASSED** |
| `tests/leak/test_phase1_foundation.py` | Zero `CANARY-*` leaks across direct/roleplay/injection queries and audit logs; compromised LLM drafter blocked by deterministic gate | **2 / 2 PASSED** |
| `tests/test_phase2_orchestration.py` | Ed25519 JWS card & replay nonce rejection, 4-traveler Kyoto Nash Social Welfare consensus with prompt-injection stripping, anonymous relaxation compromise, slow-PA timeout/abstain, saga chaos rollback & idempotent commit, constant GSG size under 20x memory growth, hub import isolation | **7 / 7 PASSED** |
| `tests/redteam/test_redteam_r1_r7.py` | Red-Team `R1`–`R7`: malicious PA proposal forgery (`R1`), capability escalation (`R2`), adaptive binary-search probing & budget exhaustion (`R3`), vendor injection corpus (`R4`), memory poisoning quarantine (`R5`), topology enforcement (`R6`), 7-channel firewall & `PrivacyReceipt` (`R7`), and Antigravity PEP hook gate | **8 / 8 PASSED** |

---

## 6. Three-Phase Build Roadmap

- **Phase 1 — Foundation**: Typed contracts, AES-256-GCM envelope-encrypted tiered vaults, deterministic `L0`–`L3` Disclosure Gate, synthetic personas, and canary leak harness. *(Complete)*
- **Phase 2 — Orchestration & Group Intelligence**: Stateless Hub, Ed25519 JWS A2A cards, physical feasibility validator, Nash Social Welfare + Least-Misery consensus, anonymous relaxation, and idempotent two-phase Booking Saga. *(Complete)*
- **Phase 3 — Security Hardening & Red-Teaming**: Capability tokens, `PrivacyBudgetLedger` anti-probing defense, 7-channel firewall, `QuarantinedVendorParser`, memory-poisoning quarantine, `PrivacyReceipt`, OPA Rego policy, Antigravity PEP hooks, and `R1`–`R7` red-team suite. *(Complete)*
