from bot.services.order_lifecycle import can_transition_fulfillment


def test_fulfillment_transitions_allow_only_explicit_safe_paths():
    assert can_transition_fulfillment("not_started", "processing")
    assert can_transition_fulfillment("pending", "processing")
    assert can_transition_fulfillment("awaiting_provider_review", "processing")
    assert can_transition_fulfillment("processing", "completed")
    assert can_transition_fulfillment("processing", "rejected")


def test_fulfillment_transitions_reject_skips_and_terminal_rewrites():
    assert not can_transition_fulfillment("not_started", "completed")
    assert not can_transition_fulfillment("not_started", "rejected")
    assert not can_transition_fulfillment("completed", "processing")
    assert not can_transition_fulfillment("rejected", "processing")
    assert not can_transition_fulfillment("failed", "processing")
    assert not can_transition_fulfillment("unknown", "processing")


def test_fulfillment_transition_does_not_model_payment_or_notification():
    assert not can_transition_fulfillment("processing", "paid")
    assert not can_transition_fulfillment("processing", "sent")
