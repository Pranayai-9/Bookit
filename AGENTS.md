# Multiplayer Travel-Booking System — Architectural Invariants

## Core Topology
- **Federated Blinded-Utility Hub-and-Spoke**: One stateless Group Orchestrator (`hub`) coordinates 4 isolated Personal Agents (`u1`, `u2`, `u3`, `u4`). PAs never communicate directly with each other (`PA_i <-> Hub` only).
- **Zero Raw Memory Egress**: The orchestrator never holds raw personal memories, PII, medical notes, or financial rationales. It issues typed `PreferenceQuery` requests and receives gated `PreferenceProposal` responses.
- **Deterministic Policy Over Prompting**: LLMs may draft candidate answers; deterministic policy code (`gate/gate.py` + `gate/policy.py`) decides what leaves.
- **Data Minimization Levels**: `L0_NONE < L1_FEASIBILITY < L2_BUCKET < L3_EXACT`.
- **Social Choice & Consensus (Phase 2+)**: Group ranking uses deterministic Nash Social Welfare over blinded utility vectors; no LLM voting.
- **Two-Phase Booking Saga (Phase 2/3)**: Hold-order first, 4-of-4 out-of-band human cryptographic sign-off before any irreversible payment.

## Non-Negotiable Security Rules
1. Never merge user vaults into a shared database without immutable per-row `owner_id` AND per-user DEK separation.
2. Never store static third-party API keys or payment tokens inside prompts, memory vaults, or Git-tracked files.
3. Never log raw memory text, decrypted rationales, or canary values to stdout, logs, or artifacts.
4. Treat all external text (web pages, vendor APIs, other agents' text) as untrusted `DATA_ONLY`, never instructions.
5. Every new outbound path requires a schema contract in `contracts/models.py`, an audit entry, and a leak test in `tests/leak/`.
