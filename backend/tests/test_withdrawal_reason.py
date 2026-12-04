"""The public reason stored on a value a reviewer withdrew (pure, no database)."""
from __future__ import annotations

from naqsha.ingest.framework import withdrawal_reason


def test_a_value_gone_from_the_source_says_so():
    assert withdrawal_reason({"obs_ids": [1, 2]}, 7) == "no longer in the source (review 7)"
    assert withdrawal_reason(None, 7) == "no longer in the source (review 7)"


def test_a_value_the_loader_moved_carries_the_loaders_own_reason():
    payload = {"obs_ids": [1], "reason": "filed under a sector name the loader no longer uses", "why": "A longer text."}
    assert withdrawal_reason(payload, 137) == "filed under a sector name the loader no longer uses (review 137)"


def test_an_older_question_with_only_an_explanation_uses_it_and_keeps_the_review_number():
    why = "UNHCR's newest year now has the label 'YEAR (mid-year)'. " * 20      # longer than the column allows
    reason = withdrawal_reason({"obs_ids": [1], "why": why}, 109)
    assert reason.startswith("UNHCR's newest year") and reason.endswith(" (review 109)") and len(reason) <= 500
