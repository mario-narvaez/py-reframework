"""Decide completed versus stopped from the recorded run outcome."""

from pathlib import Path

from py_reframework.run import RunOutcome, TransactionSuite, determine_outcome, format_outcome

RUN_DIR = Path("output") / "2026-12-18_10-00-00"


def modifier(outcome: dict | None = None, transactions: int = 3) -> TransactionSuite:
    suite = TransactionSuite(Path("settings.csv"), RUN_DIR)
    suite.completed = True
    suite.batch = {"transactions": [{}] * transactions}
    if outcome is not None:
        suite.batch["outcome"] = outcome
    return suite


def recorded(successes=0, business=0, system=0, skipped=0, stop_reason="") -> dict:
    return {
        "successes": successes,
        "business_failures": business,
        "system_failures": system,
        "skipped": skipped,
        "stop_reason": stop_reason,
    }


def test_batch_with_item_failures_completes() -> None:
    outcome = determine_outcome(modifier(recorded(1, 1, 1)), RUN_DIR)
    assert outcome == RunOutcome(
        False,
        counts={"successes": 1, "business_failures": 1, "system_failures": 1, "skipped": 0},
        run_dir=RUN_DIR,
    )


def test_recorded_stop_reason_stops_even_when_every_item_is_recorded() -> None:
    outcome = determine_outcome(
        modifier(recorded(0, 0, 3, stop_reason="Stopped after 3 consecutive system failures.")),
        RUN_DIR,
    )
    assert outcome.stopped
    assert outcome.reason == "Stopped after 3 consecutive system failures."
    assert outcome.counts["system_failures"] == 3


def test_unrecorded_items_mean_the_run_stopped() -> None:
    outcome = determine_outcome(modifier(recorded(1)), RUN_DIR)
    assert outcome.stopped
    assert "Not all transactions were processed" in outcome.reason


def test_missing_outcome_means_the_run_stopped() -> None:
    outcome = determine_outcome(modifier(), RUN_DIR)
    assert outcome.stopped
    assert "before recording its outcome" in outcome.reason
    assert outcome.counts is None


def test_batch_initialization_error_stops_the_run() -> None:
    suite = TransactionSuite(Path("settings.csv"), RUN_DIR)
    suite.completed = True
    suite.error = "Input CSV must contain at least one transaction"
    outcome = determine_outcome(suite, RUN_DIR)
    assert outcome == RunOutcome(True, suite.error, run_dir=RUN_DIR)


def test_unprepared_tasks_stop_the_run() -> None:
    outcome = determine_outcome(TransactionSuite(Path("settings.csv"), RUN_DIR), RUN_DIR)
    assert outcome.stopped
    assert outcome.reason == "Robot could not prepare transaction tasks."


def test_completed_summary_lists_counts_and_output_folder() -> None:
    text = format_outcome(determine_outcome(modifier(recorded(2, 1)), RUN_DIR))
    lines = text.splitlines()
    assert lines[1] == "Run completed"
    assert "  Successful:        2" in lines
    assert "  Business failures: 1" in lines
    assert "  System failures:   0" in lines
    assert f"  Output folder:     {RUN_DIR}" in lines
    assert not any("Reason" in line or "Skipped" in line for line in lines)


def test_stopped_summary_shows_reason_skipped_items_and_output_folder() -> None:
    text = format_outcome(
        determine_outcome(modifier(recorded(1, 0, 1, 1, "Run stopped after X")), RUN_DIR)
    )
    lines = text.splitlines()
    assert lines[1] == "Run stopped"
    assert "  Reason:            Run stopped after X" in lines
    assert "  Skipped:           1" in lines
    assert f"  Output folder:     {RUN_DIR}" in lines


def test_stopped_summary_before_a_run_folder_exists() -> None:
    text = format_outcome(RunOutcome(True, "Cannot start run: bad settings"))
    assert "Run stopped" in text
    assert "Cannot start run: bad settings" in text
    assert "Output folder" not in text
    assert "Successful" not in text
