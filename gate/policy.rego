package travel.agent.authz

default allow = false

# Allow read-only travel search if OBO token has valid nested actor claim
allow {
    input.tool_name == "search_offers"
    input.jwt.aud == "mcp://travel_booking"
    input.jwt.act.sub == "spiffe://trip-mesh/agent/orchestrator"
    input.jwt.scope[_] == "travel:search"
}

# Allow creating an UNPAID HOLD ORDER only after adversarial verifier PASS
allow {
    input.tool_name == "create_hold_order"
    input.jwt.aud == "mcp://travel_booking"
    input.args.order_type == "hold"
    input.verifier_verdict == "PASS"
    input.args.total_amount_usd <= input.group_budget_ceiling_usd
}

# Allow irreversible payment ONLY when 4-of-4 out-of-band human signatures exist
allow {
    input.tool_name == "execute_hold_payment"
    input.jwt.aud == "mcp://travel_booking"
    count(input.verified_human_signoffs) == 4
    input.price_changed == false
    input.now_epoch < input.payment_required_by_epoch
}
