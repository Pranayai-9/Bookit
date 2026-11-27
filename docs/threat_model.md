# Threat Model — Multiplayer Travel-Booking Agent

## 1. Assets
1. **Personal Memory Vaults** (`data/vaults/<user_id>_vault.db`): Tiered episodic, semantic, and profile records + embeddings.
2. **Cryptographic Keys**: Per-user Data Encryption Keys (DEKs) and Key Encryption Key (KEK) / KMS master key.
3. **Payment & Delegation Tokens**: OAuth 2.1 / RFC 8693 OBO tokens and per-user payment authorization tokens.
4. **Group State Graph (GSG)**: Shared itinerary candidates, blinded utility vectors, and anonymized refinement hints.
5. **Hash-Chained Audit Log** (`data/audit_chain.jsonl`): Tamper-evident record of all disclosure decisions.

## 2. Adversaries
- **A1**: Curious or compromised member Personal Agent.
- **A2**: Compromised Group Orchestrator (hub).
- **A3**: Malicious vendor content / indirect prompt injection (hotel descriptions, airline fare notes).
- **A4**: Network attacker (eavesdropping, replay, MITM).
- **A5**: Insider with database/filesystem access.
- **A6**: Repeated-probe / compositional attacker (adaptive feasibility queries to binary-search budgets or secrets).

## 3. Seven Leakage Channels & Owners
| # | Channel | Owner | Primary Control | Verification Test |
|---|---------|-------|-----------------|-------------------|
| 1 | Final user-facing output | `@security` | `gate/gate.py` + `PreferenceProposal` guard | `tests/leak/test_phase1_foundation.py` |
| 2 | Inter-agent messages (Hub <-> PA) | `@architect` / `@security` | Typed Pydantic contracts (`extra="forbid"`) + JWS/JCS A2A | `tests/leak/test_phase1_foundation.py` |
| 3 | Tool inputs & outputs | `@security` | Tool-Input Minimizer + Tool-Output Sanitizer (`DATA_ONLY`) | Phase 3 red-team suite |
| 4 | Shared memory / GSG | `@orchestrator-dev` | Blinded scalar utilities + opaque reason enums only | Phase 2 scenario suite |
| 5 | Application & audit logs | `@security` | Hash-chained metadata-only audit log (no raw values) | `tests/leak/test_phase1_foundation.py` |
| 6 | IDE / agent artifacts | `@qa` | Synthetic personas only; canary regex sweep | `tests/leak/test_phase1_foundation.py` |
| 7 | Embeddings / vector store | `@backend` | Encrypted embeddings at rest; RAM-only on unlock; wipe on lock | `tests/test_vault_and_gate.py` |

## 4. STRIDE Per Component (Phase 1)
- **Vault (`vault/crypto.py`, `vault/store.py`)**:
  - *Spoofing / Elevation*: Mitigated by ABAC `principal_id == owner_id` checks and trip-scoped field allowlists.
  - *Information Disclosure*: Mitigated by AES-256-GCM envelope encryption (including embeddings), `LOCKED` state key zeroization, and crypto-shredding.
- **Disclosure Gate (`gate/policy.py`, `gate/gate.py`)**:
  - *Tampering / Bypass*: Mitigated by deterministic reducer (`L3 -> L2 -> L1 -> L0`), coarse bucketing, and `PreferenceProposal` constructor stamp verification.
  - *Repudiation*: Mitigated by SHA-256 hash-chained append-only audit log.
- **Personal Agent (`pa/agent.py`)**:
  - *Prompt Injection (ASI01)*: Mitigated by `<data>` delimiting, zero network tools, and deterministic gate enforcement outside the LLM.
