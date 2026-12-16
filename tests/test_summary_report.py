"""The summary matrix runs, holds its expectations, and repeats itself."""

from dataclasses import replace

from eval import summary_report
from eval.summary_report import SCENARIOS, markdown, run

EXPECTED_DOMAINS = {"technology", "marketing", "finance"}


def test_the_summary_matrix_holds_every_expectation():
    data = run()
    assert data["mismatches"] == []
    assert len(data["rows"]) == len(SCENARIOS)
    # Composition is deterministic (roadmap rule 5).
    assert run()["rows"] == data["rows"]


def test_the_matrix_covers_more_than_one_domain():
    domains = {scenario.domain for scenario in SCENARIOS}
    assert domains == EXPECTED_DOMAINS


def test_the_report_states_the_numbers_it_measured():
    data = run()
    text = markdown(data)
    totals = data["totals"]
    assert f"**{totals['composed']} composed**" in text
    assert f"**{totals['verified']}/{totals['scenarios']}**" in text
    assert "Every scenario matched its expectation." in text


def test_a_failed_expectation_is_reported_not_hidden():
    original = summary_report.SCENARIOS
    summary_report.SCENARIOS = (replace(original[0], expect_source="none"),)
    try:
        data = summary_report.run()
    finally:
        summary_report.SCENARIOS = original
    assert data["mismatches"]
    assert "expected none" in data["mismatches"][0]
