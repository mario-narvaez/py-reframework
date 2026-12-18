"""Run a Robot task with all of its output in one unique run directory."""

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from robot import run
from robot.api import SuiteVisitor
from robot.running import TestSuite
from robot.utils.escaping import escape

from .config import load_settings
from .exceptions import SystemFailure
from .portal_support import create_run_directory
from .transactions import initialize_batch

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_RULE = "=" * 60


class TransactionSuite(SuiteVisitor):
    def __init__(self, config_path: Path, run_dir: Path) -> None:
        self.config_path = config_path
        self.run_dir = run_dir
        self.batch = None
        self.completed = False
        self.error = ""

    def visit_suite(self, suite: TestSuite) -> None:
        suite.setup.config(name="Fail", args=("Cannot prepare transaction tasks.",))
        try:
            batch = initialize_batch(str(self.config_path), str(self.run_dir))
        except SystemFailure as error:
            self.error = str(error)
            suite.tests.clear()
            task = suite.tests.create(name="Initialize batch")
            task.body.create_keyword(name="No Operation")
            suite.setup.config(name="Fail", args=(str(error),))
            self.completed = True
            return

        self.batch = batch
        suite.tests.clear()
        suite.teardown.config(name="Finish Transaction Suite")
        for index, transaction in enumerate(batch["transactions"]):
            identifier = escape(transaction["transaction_id"]) or "(missing ID)"
            task = suite.tests.create(name=f"Transaction {index + 1:03d}: {identifier}")
            task.body.create_keyword(name="Process One Transaction", args=(index,))
        suite.setup.config(name="Begin Transaction Suite", args=(batch,))
        self.completed = True


@dataclass(frozen=True)
class RunOutcome:
    """What happened to a batch run, independent of its exit code."""

    stopped: bool
    reason: str = ""
    counts: dict[str, int] | None = None
    run_dir: Path | None = None


def determine_outcome(modifier: TransactionSuite, run_dir: Path) -> RunOutcome:
    """Decide from the recorded outcome whether the batch completed or stopped."""
    if modifier.error:
        return RunOutcome(True, modifier.error, run_dir=run_dir)
    if not modifier.completed or modifier.batch is None:
        return RunOutcome(True, "Robot could not prepare transaction tasks.", run_dir=run_dir)
    outcome = modifier.batch.get("outcome")
    if not outcome:
        return RunOutcome(
            True, "The run ended before recording its outcome; see log.html.", run_dir=run_dir
        )
    counts = {
        name: outcome[name]
        for name in ("successes", "business_failures", "system_failures", "skipped")
    }
    if outcome["stop_reason"]:
        return RunOutcome(True, outcome["stop_reason"], counts, run_dir)
    if sum(counts.values()) < len(modifier.batch["transactions"]):
        return RunOutcome(
            True, "Not all transactions were processed; see log.html.", counts, run_dir
        )
    return RunOutcome(False, counts=counts, run_dir=run_dir)


def format_outcome(outcome: RunOutcome) -> str:
    lines = [_RULE, "Run stopped" if outcome.stopped else "Run completed"]
    if outcome.stopped:
        lines.append(f"  Reason:            {outcome.reason}")
    if outcome.counts is not None:
        lines.extend([
            f"  Successful:        {outcome.counts['successes']}",
            f"  Business failures: {outcome.counts['business_failures']}",
            f"  System failures:   {outcome.counts['system_failures']}",
        ])
        if outcome.counts["skipped"]:
            lines.append(f"  Skipped:           {outcome.counts['skipped']}")
    if outcome.run_dir is not None:
        lines.append(f"  Output folder:     {outcome.run_dir}")
    lines.append(_RULE)
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", choices=("batch", "single"), default="batch")
    parser.add_argument("--config", type=Path, default=_PROJECT_ROOT / "process" / "config.csv")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--start-date", default="")
    parser.add_argument("--end-date", default="")
    args = parser.parse_args(argv)
    if args.task == "batch" and (args.start_date or args.end_date):
        parser.error("--start-date and --end-date are only valid for --task single")

    try:
        config_path = args.config.resolve()
        settings = load_settings(config_path)
        run_dir = create_run_directory(settings.output_dir)
    except (SystemFailure, OSError, RuntimeError, ValueError) as error:
        print(f"Cannot start run: {error}", file=sys.stderr)
        if args.task == "batch":
            print(format_outcome(RunOutcome(True, f"Cannot start run: {error}")), flush=True)
        return 1

    task = "process_transactions.robot" if args.task == "batch" else "download_statement.robot"
    task_path = _PROJECT_ROOT / "code" / "robot" / "tasks" / task
    variables = [
        f"CONFIG_FILE:{config_path}",
        f"RUN_DIR:{run_dir}",
        f"HEADLESS:{args.headless}",
    ]
    modifier = None
    options = {}
    if args.task == "single":
        variables.extend([f"START_DATE:{args.start_date}", f"END_DATE:{args.end_date}"])
    else:
        modifier = TransactionSuite(config_path, run_dir)
        options["prerunmodifier"] = modifier
    print(f"Run output: {run_dir}", flush=True)
    result = run(str(task_path), outputdir=str(run_dir), variable=variables, **options)
    if modifier:
        print(format_outcome(determine_outcome(modifier, run_dir)), flush=True)
    if modifier and not modifier.completed:
        print("Cannot start run: Robot could not prepare transaction tasks.", file=sys.stderr)
        return 1
    if result == 0 and modifier and modifier.batch and modifier.batch.get("initialization_failed"):
        return 1
    return result


if __name__ == "__main__":
    raise SystemExit(main())
