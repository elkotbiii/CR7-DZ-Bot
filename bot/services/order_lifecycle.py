"""Explicit fulfillment transition policy; payment and notification are separate."""
from __future__ import annotations

ALLOWED_FULFILLMENT_TRANSITIONS = {
    "not_started": {"processing"},
    "pending": {"processing"},
    "awaiting_provider_review": {"processing"},
    "processing": {"completed", "rejected"},
    "completed": set(),
    "rejected": set(),
    "failed": set(),
}


def can_transition_fulfillment(current: str, target: str) -> bool:
    """Return whether an administrator may perform this explicit transition."""
    return target in ALLOWED_FULFILLMENT_TRANSITIONS.get(current, set())
