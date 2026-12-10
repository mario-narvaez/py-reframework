"""Run a Robot task with all of its output in one unique run directory."""

import argparse
import sys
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


class TransactionSuite(SuiteVisitor):
    def __init__(self, config_path: Path, run_dir: Path) -> None:
        self.config_path = config_path
        self.run_dir = run_dir
        self.batch = None
        self.completed = False

    def visit_suite(self, suite: TestSuite) -> None:
        suite.setup.config(name="Fail", args=("Cannot prepare transaction tasks.",))
        try:
            batch = initialize_batch(str(self.config_path), str(self.run_dir))
        except SystemFailure as error:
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
    if modifier and not modifier.completed:
        print("Cannot start run: Robot could not prepare transaction tasks.", file=sys.stderr)
        return 1
    if result == 0 and modifier and modifier.batch and modifier.batch.get("initialization_failed"):
        return 1
    return result


if __name__ == "__main__":
    raise SystemExit(main())
