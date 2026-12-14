"""Budget policy changes preserve cumulative spend and the hard ceiling."""
import pytest

from app.ocr.terra_budget import TerraBudget, TerraBudgetExceeded


def test_explicit_eight_dollar_budget_keeps_prior_spend_and_allows_sol_reservation(tmp_path):
    budget = TerraBudget(tmp_path / 'budget.sqlite', limit_nanos=8_000_000_000)
    budget.import_prior_usage('3.8043314', reference='existing-spend')
    before = budget.snapshot()
    budget.reserve(model='gpt-6.2-sol')
    after = budget.snapshot()
    assert before['limit_usd'] == after['limit_usd'] == 8
    assert after['estimated_spent_usd'] == before['estimated_spent_usd'] == 3.8043314
    assert after['reserved_or_unknown_usd'] == .3
    assert after['remaining_usd'] == pytest.approx(3.8956686)


def test_shared_reservations_stop_at_eight_dollars_and_reject_larger_override(tmp_path):
    with pytest.raises(ValueError):
        TerraBudget(tmp_path / 'budget.sqlite', limit_nanos=11_000_000_000)
    budget = TerraBudget(tmp_path / 'budget.sqlite', limit_nanos=8_000_000_000)
    budget.import_prior_usage('7.7', reference='existing-spend')
    budget.reserve(model='gpt-6.2-sol')
    with pytest.raises(TerraBudgetExceeded, match=r'\$8'):
        budget.reserve()
    assert budget.snapshot()['remaining_usd'] == 0


def test_smaller_budget_still_applies_and_reports_its_actual_limit(tmp_path):
    budget = TerraBudget(tmp_path / 'budget.sqlite', limit_nanos=300_000_000)
    budget.reserve(model='gpt-6.2-sol')
    with pytest.raises(TerraBudgetExceeded, match=r'\$0\.3'):
        budget.reserve()
