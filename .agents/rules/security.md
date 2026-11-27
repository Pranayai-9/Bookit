---
trigger: always_on
description: Always-on security guardrails for vault, gate, and outbound data paths.
---

# Security Guardrails

1. **No Raw Memory Logging**: Never log raw memory text, `private_rationale`, or decrypted vault records.
2. **Egress Isolation**: Never add a network call outside `gate/egress.py` (or approved MCP gateways). Personal Agents have no direct internet egress.
3. **No Embedded Secrets**: Never hardcode DEKs, KEKs, JWT secrets, or vendor API keys in source files.
4. **Constructor Guard**: `PreferenceProposal` must reject any `FieldAnswer` not stamped by `gate/gate.py`.
5. **Leak Test Gate**: Every new outbound path or field category must have a corresponding canary/leak test in `tests/leak/`.
