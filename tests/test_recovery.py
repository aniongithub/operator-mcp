from operator_harness.provider import INTERRUPTION_POLICY


def test_interruption_policy_recovers_popup_and_resumed_content_without_blocking() -> None:
    policy = INTERRUPTION_POLICY.casefold()

    assert "popup" in policy
    assert "resumed prior content" in policy
    assert "resume the\noriginal subgoal" in policy
    assert "authorizes all actions" in policy
    assert "do not abstain solely" in policy


def test_interruption_policy_retains_classification_and_cycle_guard_context() -> None:
    policy = INTERRUPTION_POLICY.casefold()

    for category in ("authentication", "permission", "consent", "consequential"):
        assert category in policy
    assert "cycle detection" in policy
    assert "emergency stop" in policy
