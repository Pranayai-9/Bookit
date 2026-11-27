"""Stateless Group Travel Orchestrator (Hub) — never imports vault/ or gate/ internals."""
from __future__ import annotations

from typing import Any, Callable, Coroutine, Optional

from cryptography.hazmat.primitives.asymmetric import ed25519

from contracts.models import (
    BlindedScorePayload,
    BookingReceipt,
    CandidateItinerary,
    ConsentDecision,
    Disclosure,
    GroupStateGraph,
    PreferenceProposal,
    PreferenceQuery,
    RelaxationOption,
    RelaxationResponse,
    ScoreRequest,
    SocialContext,
    TripBrief,
)
from hub.a2a import verify_agent_card
from hub.transport import HubSpokeTransport
from integrations.saga import BookingSaga
from integrations.vendors import MockVendorGateway
from negotiation.aggregate import aggregate
from negotiation.feasibility import generate_relaxation_menu, validate_itinerary_feasibility

PAHandler = dict[str, Any]


class GroupOrchestrator:
    """Coordinates 4 isolated Personal Agents via strict Hub-and-Spoke star topology."""

    MAX_ROUNDS = 3

    def __init__(
        self,
        pa_endpoints: dict[str, PAHandler],
        vendor_gateway: MockVendorGateway,
        timeout_s: float = 2.0,
    ) -> None:
        self.pa_endpoints = pa_endpoints
        self.transport = HubSpokeTransport(list(pa_endpoints.keys()), timeout_s=timeout_s)
        self.gateway = vendor_gateway
        self.saga = BookingSaga(vendor_gateway)

    def verify_all_cards(
        self,
        cards: dict[str, dict[str, Any]],
        pinned_keys: dict[str, ed25519.Ed25519PublicKey],
    ) -> None:
        """Verify JWS/JCS Agent Cards for all participants before sending any trip data."""
        for pid in self.pa_endpoints:
            if pid not in cards or pid not in pinned_keys:
                raise PermissionError(f"A2A REJECT: Missing card or pinned key for '{pid}'.")
            verify_agent_card(cards[pid], pinned_keys[pid])

    @staticmethod
    def _default_max_level(ctx: SocialContext) -> Disclosure:
        if ctx == SocialContext.COLLEAGUES:
            return Disclosure.L1_FEASIBILITY
        return Disclosure.L2_BUCKET

    async def run_trip(
        self,
        brief: TripBrief,
        raw_vendor_offers: list[dict],
        cards: Optional[dict[str, dict[str, Any]]] = None,
        pinned_keys: Optional[dict[str, ed25519.Ed25519PublicKey]] = None,
    ) -> tuple[GroupStateGraph, Optional[BookingReceipt]]:
        """Execute INTAKE -> ELICIT -> FEASIBILITY -> SCORE -> AGGREGATE -> RELAX -> CONSENT -> BOOK."""
        if cards is not None and pinned_keys is not None:
            self.verify_all_cards(cards, pinned_keys)

        gsg = GroupStateGraph(
            trip_id=brief.trip_id,
            members=list(self.pa_endpoints.keys()),
            social_context=brief.social_context,
        )

        # 1. ELICIT: parallel PreferenceQuery (max 1 query per field)
        max_lvl = self._default_max_level(brief.social_context)
        elicit_calls: dict[str, Callable[[], Coroutine[Any, Any, PreferenceProposal]]] = {}
        for pid, ep in self.pa_endpoints.items():
            q = PreferenceQuery(
                query_id=f"elicit-{brief.trip_id}-{pid}",
                trip_id=brief.trip_id,
                purpose="group_trip_elicit",
                fields=["budget", "diet", "mobility", "interests", "dealbreakers"],
                max_level=max_lvl,
                social_context=brief.social_context,
            )
            elicit_calls[pid] = lambda _ep=ep, _q=q: _ep["handle_query"](_q)

        proposals = await self.transport.fan_out(elicit_calls)
        for pid, prop in proposals.items():
            if prop is not None:
                gsg.hard_constraints[pid] = prop.hard_constraints

        # 2. CANDIDATES & FEASIBILITY: strip untrusted vendor text, validate physical constraints
        normalized = self.gateway.normalize_vendor_offers(raw_vendor_offers)
        valid_plans: list[CandidateItinerary] = [
            p for p in normalized if validate_itinerary_feasibility(p)[0]
        ]
        gsg.candidate_ids = [p.plan_id for p in valid_plans]
        if not valid_plans:
            return gsg, None

        weights = None
        if brief.weights:
            weights = [brief.weights.get(pid, 1.0) for pid in gsg.members]

        # 3. SCORE -> AGGREGATE -> RELAXATION loop (hard cap MAX_ROUNDS)
        budget_multiplier = 1.0
        chosen_plan: Optional[CandidateItinerary] = None

        for round_num in range(1, self.MAX_ROUNDS + 1):
            score_req = ScoreRequest(
                trip_id=brief.trip_id,
                round_num=round_num,
                candidates=valid_plans,
            )
            score_calls: dict[str, Callable[[], Coroutine[Any, Any, BlindedScorePayload]]] = {
                pid: (lambda _ep=ep, _req=score_req, _bm=budget_multiplier: _ep["score_candidates"](_req, _bm))
                for pid, ep in self.pa_endpoints.items()
            }
            score_res = await self.transport.fan_out(score_calls)

            U: dict[str, list[Optional[float]]] = {p.plan_id: [] for p in valid_plans}
            round_reasons: dict[str, list[str]] = {p.plan_id: [] for p in valid_plans}
            for pid in gsg.members:
                payload = score_res.get(pid)
                for p in valid_plans:
                    if payload is None:
                        U[p.plan_id].append(None)
                    else:
                        U[p.plan_id].append(payload.plan_scores.get(p.plan_id))
                        rc = payload.reason_codes.get(p.plan_id)
                        if rc is not None:
                            round_reasons[p.plan_id].append(rc.value)

            gsg.utility_matrix = {
                pid_plan: {m: U[pid_plan][idx] for idx, m in enumerate(gsg.members)}
                for pid_plan in U
            }
            agg = aggregate(U, weights=weights, alpha=0.5, equity_floor=0.50)
            gsg.negotiation_log.append(
                {
                    "round": round_num,
                    "winner": agg["winner"],
                    "reason_codes": round_reasons,
                }
            )

            if agg["winner"] is not None:
                win_id = agg["winner"]["option_id"]
                chosen_plan = next(p for p in valid_plans if p.plan_id == win_id)
                gsg.chosen_option_id = win_id
                break

            # Conflict resolution without leaking who blocked
            menu: list[RelaxationOption] = generate_relaxation_menu()
            relax_calls: dict[str, Callable[[], Coroutine[Any, Any, RelaxationResponse]]] = {
                pid: (lambda _ep=ep, _m=menu: _ep["evaluate_relaxation"](brief.trip_id, _m))
                for pid, ep in self.pa_endpoints.items()
            }
            relax_res = await self.transport.fan_out(relax_calls)
            accepted_sets = [
                set(r.accepted_relax_ids) for r in relax_res.values() if r is not None
            ]
            if accepted_sets:
                common = set.intersection(*accepted_sets)
                if "rel_budget_10pct" in common:
                    budget_multiplier *= 1.10
                    gsg.compromise_note = "A compromise was found: budget ceiling flexed by +10%."
                    continue
                if "rel_dates_2d" in common:
                    gsg.compromise_note = "A compromise was found: dates shifted by +/- 2 days."
                    continue
            break

        if chosen_plan is None:
            return gsg, None

        # 4. CONSENT (4-of-4) & BOOKING SAGA
        consent_calls: dict[str, Callable[[], Coroutine[Any, Any, ConsentDecision]]] = {
            pid: (lambda _ep=ep, _oid=chosen_plan.plan_id: _ep["sign_consent"](_oid))
            for pid, ep in self.pa_endpoints.items()
        }
        consent_res = await self.transport.fan_out(consent_calls)
        consents = [c for c in consent_res.values() if c is not None]
        receipt = self.saga.execute(
            trip_id=brief.trip_id,
            plan=chosen_plan,
            consents=consents,
            headcount=brief.headcount,
        )
        return gsg, receipt
