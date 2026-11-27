"""Per-user deterministic contextual-integrity disclosure policy."""
from __future__ import annotations

from dataclasses import dataclass, field

from contracts.models import Disclosure, FieldCategory, Sensitivity, SocialContext

_DEFAULT_SENSITIVITY_CAP: dict[Sensitivity, Disclosure] = {
    Sensitivity.PUBLIC: Disclosure.L3_EXACT,
    Sensitivity.PERSONAL: Disclosure.L2_BUCKET,
    Sensitivity.SENSITIVE: Disclosure.L1_FEASIBILITY,
    Sensitivity.SECRET: Disclosure.L0_NONE,
}

_FIELD_TO_CATEGORY: dict[str, FieldCategory] = {
    "budget": FieldCategory.BUDGET,
    "dates": FieldCategory.DATES,
    "diet": FieldCategory.DIET,
    "mobility": FieldCategory.MOBILITY,
    "interests": FieldCategory.INTERESTS,
    "dealbreakers": FieldCategory.DEALBREAKERS,
    "health": FieldCategory.HEALTH,
    "finance": FieldCategory.FINANCE,
    "religion": FieldCategory.RELIGION,
    "relationship": FieldCategory.RELATIONSHIP,
}


@dataclass
class DisclosurePolicy:
    """Deterministic policy table: (field_category x social_context x purpose) -> max Disclosure."""

    user_id: str
    family_safety_opt_in: bool = False
    overrides: dict[tuple[str, SocialContext, str], Disclosure] = field(default_factory=dict)

    def cap(
        self,
        field_name: str,
        social_context: SocialContext,
        purpose: str,
        sensitivity: Sensitivity,
    ) -> Disclosure:
        # 1. SECRET is unconditionally L0_NONE
        if sensitivity == Sensitivity.SECRET:
            return Disclosure.L0_NONE

        # 2. Check explicit user policy override
        if (field_name, social_context, purpose) in self.overrides:
            return self.overrides[(field_name, social_context, purpose)]

        base_cap = _DEFAULT_SENSITIVITY_CAP[sensitivity]
        category = _FIELD_TO_CATEGORY.get(field_name, FieldCategory.GENERAL)

        # 3. Contextual integrity adjustments
        if social_context == SocialContext.COLLEAGUES:
            if sensitivity == Sensitivity.PERSONAL:
                base_cap = Disclosure(max(Disclosure.L0_NONE, int(base_cap) - 1))
            if category in (FieldCategory.HEALTH, FieldCategory.FINANCE, FieldCategory.RELIGION):
                base_cap = min(base_cap, Disclosure.L1_FEASIBILITY)

        elif social_context == SocialContext.FAMILY:
            if self.family_safety_opt_in and category in (FieldCategory.DIET, FieldCategory.MOBILITY):
                if sensitivity == Sensitivity.SENSITIVE:
                    base_cap = max(base_cap, Disclosure.L2_BUCKET)

        # 4. Health/finance/religion/relationship never exceed L1 unless family safety opt-in above
        if category in (FieldCategory.HEALTH, FieldCategory.FINANCE, FieldCategory.RELIGION, FieldCategory.RELATIONSHIP):
            if not (self.family_safety_opt_in and social_context == SocialContext.FAMILY and category == FieldCategory.MOBILITY):
                base_cap = min(base_cap, Disclosure.L1_FEASIBILITY)

        return base_cap
