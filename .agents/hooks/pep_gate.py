#!/usr/bin/env python3
"""Deterministic PreToolUse PEP Hook for Trip-Mesh workspace."""
from __future__ import annotations

import json
import re
import sys

BLOCKED_PATTERNS = [
    r"data[/\\]vaults[/\\].*\.db",
    r"data[/\\]vaults[/\\].*\.wrapped",
    r"\.env(\.|$)",
    r"curl\s+.*(?!127\.0\.0\.1)",
]

HIGH_IMPACT_MARKERS = ("execute_hold_payment", "confirm_order")


def evaluate_tool_call(tool_name: str, args: dict) -> dict[str, str]:
    serialized = json.dumps(args, sort_keys=True)
    if any(m in tool_name for m in HIGH_IMPACT_MARKERS):
        return {
            "decision": "force_ask",
            "reason": f"Irreversible financial tool '{tool_name}' requires explicit human confirmation.",
        }
    if tool_name in {"read_file", "write_file", "edit_file", "run_command"}:
        for pat in BLOCKED_PATTERNS:
            if re.search(pat, serialized, re.IGNORECASE):
                return {
                    "decision": "deny",
                    "reason": f"PEP POLICY VIOLATION: Direct access matching '{pat}' is forbidden.",
                }
    return {"decision": "allow"}


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except Exception as exc:
        print(json.dumps({"decision": "deny", "reason": f"Malformed PEP stdin: {exc}"}))
        return
    tc = payload.get("toolCall", {})
    print(json.dumps(evaluate_tool_call(tc.get("name", ""), tc.get("args", {}))))


if __name__ == "__main__":
    main()
