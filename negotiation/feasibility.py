"""Deterministic physical, temporal, and transit-buffer feasibility validator."""
from __future__ import annotations

from contracts.models import ActivitySlot, CandidateItinerary, RelaxationOption


def validate_itinerary_feasibility(plan: CandidateItinerary) -> tuple[bool, list[str]]:
    """Verify activity time windows, POI opening hours, and >= 0.5h transit buffers."""
    errors: list[str] = []
    by_day: dict[int, list[ActivitySlot]] = {}

    for act in plan.activities:
        if act.start_hour >= act.end_hour:
            errors.append(f"Day {act.day} {act.poi_name}: invalid time window.")
        if act.start_hour < act.open_hour or act.end_hour > act.close_hour:
            errors.append(f"Day {act.day} {act.poi_name}: scheduled outside opening hours.")
        by_day.setdefault(act.day, []).append(act)

    for day, slots in by_day.items():
        slots_sorted = sorted(slots, key=lambda s: s.start_hour)
        for i in range(len(slots_sorted) - 1):
            if slots_sorted[i].end_hour + 0.5 > slots_sorted[i + 1].start_hour:
                errors.append(
                    f"Day {day}: insufficient transit buffer between "
                    f"{slots_sorted[i].poi_name} and {slots_sorted[i + 1].poi_name}."
                )

    return len(errors) == 0, errors


def generate_relaxation_menu() -> list[RelaxationOption]:
    """Standard anonymous compromise menu when all candidates are vetoed."""
    return [
        RelaxationOption(
            relax_id="rel_budget_10pct",
            description="Increase per-person budget ceiling by 10%",
            dimension="budget",
            delta=0.10,
        ),
        RelaxationOption(
            relax_id="rel_dates_2d",
            description="Shift trip dates by +/- 2 days for lower fares",
            dimension="dates",
            delta=2.0,
        ),
        RelaxationOption(
            relax_id="rel_walk_plus_1km",
            description="Allow +1 km/day walking with rest stops",
            dimension="walking",
            delta=1.0,
        ),
    ]
