"""Exercise the Robot batch against a local, deterministic portal."""

import csv
import os
import re
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

PAGE = """<!doctype html>
<nav><a href="/login">Login</a></nav>
<button data-testid="sidebar-toggle">Toggle</button>
<aside data-testid="sidebar"><a href="/banking">Banking</a></aside>
<section id="login" hidden>
  <input data-testid="username-input">
  <input data-testid="password-input" type="password">
  <button data-testid="login-button">Login</button>
</section>
<section id="banking" hidden>
  <input data-testid="start-date" type="date">
  <input data-testid="end-date" type="date">
  <button data-testid="apply-date-range" disabled>Apply Range</button>
  <div data-testid="date-range-display" hidden></div>
  <button data-testid="download-statement" disabled>Download</button>
</section>
<script>
let loggedIn = false;
const sidebar = document.querySelector('[data-testid="sidebar"]');
const login = document.getElementById('login');
const banking = document.getElementById('banking');
const startField = document.querySelector('[data-testid="start-date"]');
const endField = document.querySelector('[data-testid="end-date"]');
const apply = document.querySelector('[data-testid="apply-date-range"]');
const display = document.querySelector('[data-testid="date-range-display"]');
const download = document.querySelector('[data-testid="download-statement"]');
let needsClear = false;
let clearedStart = false;
let clearedEnd = false;
function updateRange(event) {
    if (needsClear && event.target.value === '') {
        if (event.target === startField) clearedStart = true;
        if (event.target === endField) clearedEnd = true;
        if (clearedStart && clearedEnd) needsClear = false;
    }
    const complete = Boolean(startField.value && endField.value);
    apply.disabled = !complete;
    download.disabled = true;
    display.hidden = !complete;
    display.textContent = `Selected: ${startField.value} to ${endField.value} (30 days)`;
}
startField.addEventListener('input', updateRange);
endField.addEventListener('input', updateRange);
apply.onclick = () => {
    if (!needsClear) download.disabled = false;
};
document.querySelector('[data-testid="sidebar-toggle"]').onclick = () => {
    sidebar.hidden = !sidebar.hidden;
};
document.querySelector('nav a').onclick = e => {
    e.preventDefault();
    login.hidden = false;
    banking.hidden = true;
};
sidebar.querySelector('a').onclick = e => {
    e.preventDefault();
    if (loggedIn) {
        login.hidden = true;
        banking.hidden = false;
    }
};
document.querySelector('[data-testid="login-button"]').onclick = () => {
    const username = document.querySelector('[data-testid="username-input"]').value;
    const password = document.querySelector('[data-testid="password-input"]').value;
    if (username !== 'admin' || password !== 'admin123') {
        const error = document.createElement('div');
        error.dataset.testid = 'username-error';
        error.textContent = 'Invalid username';
        document.body.appendChild(error);
        return;
    }
    const close = document.createElement('button');
    close.dataset.testid = 'close-success-dialog';
    close.textContent = 'Close';
    close.onclick = () => {
        loggedIn = true;
        close.remove();
    };
    document.body.appendChild(close);
};
document.querySelector('[data-testid="download-statement"]').onclick = () => {
    const start = document.querySelector('[data-testid="start-date"]').value;
    const end = document.querySelector('[data-testid="end-date"]').value;
    needsClear = true;
    clearedStart = false;
    clearedEnd = false;
    const content = start === '2025-02-01'
        ? 'invalid statement'
        : `BANK STATEMENT\\nDate Range: ${start} to ${end}\\n`;
    const url = URL.createObjectURL(new Blob([content], {type: 'text/plain'}));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'statement.txt';
    link.click();
};
</script>
"""


@pytest.fixture
def portal():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/":
                self.send_error(404)
                return
            self.server.requests += 1
            self.server.request_times.append(time.monotonic())
            self.server.cookies.append(self.headers.get("Cookie", ""))
            status = self.server.statuses.pop(0) if self.server.statuses else 200
            body = self.server.page.encode("utf-8")
            self.send_response(status)
            self.send_header("Set-Cookie", "retry-check=seen; Path=/")
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.statuses = []
    server.requests = 0
    server.request_times = []
    server.cookies = []
    server.page = PAGE
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def prepare_batch(
    tmp_path: Path, portal, rows: str, delay: int = 0, username: str = "admin",
    retries: int = 1, password: str = "admin123",
):
    input_dir = tmp_path / "process" / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    (input_dir / "transactions.csv").write_text(
        "transaction_id,start_date,end_date\n" + rows, encoding="utf-8"
    )
    config = tmp_path / "settings.csv"
    config.write_text(
        f"setting,value\nportal_url,http://127.0.0.1:{portal.server_port}/\n"
        "input_csv,process/input/transactions.csv\noutput_dir,process/output/runs\n"
        f"max_retries,{retries}\nretry_delay_seconds,{delay}\ndownload_timeout_seconds,10\n"
        "demo_delay_preset,short\n"
        "demo_delay_short_seconds,1\n"
        "demo_delay_medium_seconds,3\n"
        "demo_delay_long_seconds,5\n",
        encoding="utf-8",
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "code" / "python")
    env["PORTAL_USERNAME"] = username
    env["PORTAL_PASSWORD"] = password
    command = [
        sys.executable, "-m", "robot", "--outputdir", str(tmp_path / "process" / "output" / "reports" / "robot"),
        "--variable", f"CONFIG_FILE:{config}",
        "--variable", "HEADLESS:True",
        str(ROOT / "code" / "robot" / "tasks" / "process_transactions.robot"),
    ]
    return command, env


def read_results(tmp_path: Path) -> list[dict]:
    reports = list((tmp_path / "process" / "output" / "runs").glob("*/results.csv"))
    assert len(reports) == 1
    with reports[0].open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def successful_keywords(root: ET.Element, name: str) -> list[ET.Element]:
    return [
        keyword for keyword in root.iter("kw")
        if keyword.get("name") == name
        and (status := keyword.find("status")) is not None
        and status.get("status") == "PASS"
    ]


def assert_failure_screenshot(tmp_path: Path, parent_keyword: str) -> None:
    robot_reports = tmp_path / "process" / "output" / "reports" / "robot"
    root = ET.parse(robot_reports / "output.xml").getroot()
    captures = [
        capture
        for parent in successful_keywords(root, parent_keyword)
        for capture in successful_keywords(parent, "Capture Failure Evidence")
    ]
    screenshots = [
        screenshot
        for capture in captures
        for screenshot in successful_keywords(capture, "Take Screenshot")
    ]
    assert screenshots, f"No successful failure screenshot within {parent_keyword}"
    links = [
        match
        for screenshot in screenshots
        for message in screenshot.iter("msg")
        for match in re.findall(r'href="([^"]+\.png)"', message.text or "")
    ]
    assert links, "The failure screenshot was not linked in Robot's output"
    assert any(robot_reports.joinpath(*link.split("/")).is_file() for link in links)


def run_batch(
    tmp_path: Path, portal, rows: str, username: str = "admin", delay: int = 0,
    retries: int = 1, password: str = "admin123",
) -> tuple[subprocess.CompletedProcess, list[dict]]:
    command, env = prepare_batch(
        tmp_path, portal, rows, delay, username, retries, password
    )
    result = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=90)
    return result, read_results(tmp_path)


def run_unified(
    tmp_path: Path, env: dict[str, str], *options: str
) -> subprocess.CompletedProcess:
    command = [
        sys.executable, "-m", "py_reframework.run",
        "--config", str(tmp_path / "settings.csv"), "--headless", *options,
    ]
    return subprocess.run(
        command, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=90
    )


def summary(result: subprocess.CompletedProcess) -> list[str]:
    """Return the final run summary block printed by the runner."""
    lines = result.stdout.splitlines()
    starts = [i for i, line in enumerate(lines) if line in ("Run completed", "Run stopped")]
    assert starts, result.stdout + result.stderr
    return [line.strip() for line in lines[starts[-1]:]]


def test_unified_batch_keeps_each_run_and_its_reports_together(
    tmp_path: Path, portal
) -> None:
    _, env = prepare_batch(
        tmp_path, portal, "one,2025-01-01,2025-01-31\n"
    )
    first = run_unified(tmp_path, env)
    with (tmp_path / "process" / "input" / "transactions.csv").open(
        "a", encoding="utf-8"
    ) as file:
        file.write("bad,2025-02-30,2025-03-01\n")
    second = run_unified(tmp_path, env)
    assert first.returncode == 0, first.stdout + first.stderr
    assert second.returncode != 0

    runs = list((tmp_path / "process" / "output" / "runs").iterdir())
    assert len(runs) == 2
    statuses = []
    for run_dir in runs:
        assert {file.name for file in run_dir.iterdir()} >= {
            "results.csv", "downloads", "log.html", "report.html", "output.xml"
        }
        assert (run_dir / "downloads" / "statement-001.txt").is_file()
        with (run_dir / "results.csv").open(encoding="utf-8", newline="") as file:
            statuses.append([row["status"] for row in csv.DictReader(file)])
        assert "admin123" not in (run_dir / "output.xml").read_text(encoding="utf-8")
    assert sorted(statuses) == [["success"], ["success", "business_failure"]]
    assert summary(first)[:4] == [
        "Run completed", "Successful:        1", "Business failures: 0",
        "System failures:   0",
    ]
    assert summary(second)[:4] == [
        "Run completed", "Successful:        1", "Business failures: 1",
        "System failures:   0",
    ]
    assert any(
        line == f"Output folder:     {path}" for path in runs for line in summary(first)
    )


def test_unified_batch_reports_each_item_and_links_its_failure_evidence(
    tmp_path: Path, portal
) -> None:
    _, env = prepare_batch(
        tmp_path, portal,
        "first,2025-01-01,2025-01-31\n"
        "missing-end,2025-03-01,\n"
        "missing-start,,2025-04-30\n"
        "second,2025-05-01,2025-05-31\n"
        "third,2025-06-01,2025-06-30\n"
        "fourth,2025-07-01,2025-07-31\n"
        "last,2025-08-01,2025-08-31\n",
    )
    result = run_unified(tmp_path, env)
    assert result.returncode != 0
    run_dir = next((tmp_path / "process" / "output" / "runs").iterdir())
    root = ET.parse(run_dir / "output.xml").getroot()
    tasks = list(root.iter("test"))
    assert [task.get("name") for task in tasks] == [
        "Transaction 001: first", "Transaction 002: missing-end",
        "Transaction 003: missing-start", "Transaction 004: second",
        "Transaction 005: third", "Transaction 006: fourth", "Transaction 007: last",
    ]
    assert [task.find("status").get("status") for task in tasks] == [
        "PASS", "FAIL", "FAIL", "PASS", "PASS", "PASS", "PASS"
    ]
    assert [row["status"] for row in read_results(tmp_path)] == [
        "success", "business_failure", "business_failure", "success", "success",
        "success", "success"
    ]
    evidence = []
    for task in tasks[1:3]:
        links = [
            link for message in task.iter("msg")
            for link in re.findall(r'href="([^"]+\.png)"', message.text or "")
        ]
        assert links
        assert (run_dir / links[0]).is_file()
        apply = next(kw for kw in task.iter("kw") if kw.get("name") == "Apply Demo Date Range")
        names = [kw.get("name") for kw in apply.iter("kw")]
        assert names.index("Capture Failure Evidence") < names.index("Clear Demo Dates")
        evidence.append(links[0])
    assert len(set(evidence)) == 2
    assert portal.requests == 1


def test_unified_batch_skips_remaining_items_after_system_failure(
    tmp_path: Path, portal
) -> None:
    _, env = prepare_batch(
        tmp_path, portal,
        "first,2025-01-01,2025-01-31\n"
        "second,2025-01-01,2025-01-31\n",
    )
    portal.page = PAGE.replace("apply.disabled = !complete;", "apply.disabled = true;")
    result = run_unified(tmp_path, env)
    assert result.returncode != 0
    run_dir = next((tmp_path / "process" / "output" / "runs").iterdir())
    tasks = list(ET.parse(run_dir / "output.xml").getroot().iter("test"))
    assert [task.find("status").get("status") for task in tasks] == ["FAIL", "SKIP"]
    rows = read_results(tmp_path)
    assert [row["status"] for row in rows] == ["system_failure", "skipped"]
    assert rows[1]["attempts"] == "0"
    assert "stopped" in rows[1]["error"]
    lines = summary(result)
    assert lines[0] == "Run stopped"
    assert lines[1].startswith("Reason:            Run stopped after a non-retryable failure")
    assert "System failures:   1" in lines
    assert "Skipped:           1" in lines
    assert f"Output folder:     {run_dir}" in lines


def test_unified_initialization_failure_skips_items_and_returns_nonzero(
    tmp_path: Path, portal
) -> None:
    _, env = prepare_batch(
        tmp_path, portal,
        "first,2025-01-01,2025-01-31\nsecond,2025-01-01,2025-01-31\n",
        retries=0,
    )
    portal.statuses = [503]
    result = run_unified(tmp_path, env)
    assert result.returncode != 0
    run_dir = next((tmp_path / "process" / "output" / "runs").iterdir())
    tasks = list(ET.parse(run_dir / "output.xml").getroot().iter("test"))
    assert [task.find("status").get("status") for task in tasks] == ["SKIP", "SKIP"]
    assert [row["status"] for row in read_results(tmp_path)] == ["skipped", "skipped"]
    assert "Initialization failed" in result.stdout
    assert "Suite teardown failed" in (run_dir / "output.xml").read_text(encoding="utf-8")
    lines = summary(result)
    assert lines[0] == "Run stopped"
    assert lines[1].startswith("Reason:            Initialization failed")
    assert "Skipped:           2" in lines


def test_unified_batch_stops_after_three_system_failures(
    tmp_path: Path, portal
) -> None:
    _, env = prepare_batch(
        tmp_path, portal,
        "one,2025-02-01,2025-02-28\n"
        "two,2025-01-01,2025-01-31\n"
        "three,2025-01-01,2025-01-31\n"
        "unprocessed,2025-01-01,2025-01-31\n",
        retries=0,
    )
    portal.statuses = [200, 503, 503]
    result = run_unified(tmp_path, env)
    assert result.returncode != 0
    run_dir = next((tmp_path / "process" / "output" / "runs").iterdir())
    tasks = list(ET.parse(run_dir / "output.xml").getroot().iter("test"))
    assert [task.find("status").get("status") for task in tasks] == [
        "FAIL", "FAIL", "FAIL", "SKIP"
    ]
    assert [row["status"] for row in read_results(tmp_path)] == [
        "system_failure", "system_failure", "system_failure", "skipped"
    ]
    assert portal.requests == 3
    lines = summary(result)
    assert lines[:2] == [
        "Run stopped", "Reason:            Stopped after 3 consecutive system failures."
    ]
    assert "System failures:   3" in lines


def test_unified_batch_treats_transaction_ids_as_data(
    tmp_path: Path, portal
) -> None:
    _, env = prepare_batch(
        tmp_path, portal,
        "${NO_SUCH_VARIABLE},2025-01-01,2025-01-31\n"
        "${NO_SUCH_VARIABLE},2025-01-01,2025-01-31\n",
    )
    result = run_unified(tmp_path, env)
    assert result.returncode != 0
    run_dir = next((tmp_path / "process" / "output" / "runs").iterdir())
    tasks = list(ET.parse(run_dir / "output.xml").getroot().iter("test"))
    assert [task.find("status").get("status") for task in tasks] == ["PASS", "FAIL"]
    assert [row["status"] for row in read_results(tmp_path)] == ["success", "business_failure"]


def test_unified_single_statement_shares_its_run_folder_with_reports(
    tmp_path: Path, portal
) -> None:
    _, env = prepare_batch(tmp_path, portal, "")
    result = run_unified(
        tmp_path, env, "--task", "single",
        "--start-date", "2025-01-01", "--end-date", "2025-01-31",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    runs = list((tmp_path / "process" / "output" / "runs").iterdir())
    assert len(runs) == 1
    assert {file.name for file in runs[0].iterdir()} >= {
        "downloads", "log.html", "report.html", "output.xml"
    }
    assert (runs[0] / "downloads" / "statement-001.txt").is_file()
    assert not (runs[0] / "results.csv").exists()


def test_unified_run_keeps_reports_when_input_initialization_fails(
    tmp_path: Path, portal
) -> None:
    _, env = prepare_batch(tmp_path, portal, "")
    result = run_unified(tmp_path, env)
    assert result.returncode != 0
    assert portal.requests == 0
    runs = list((tmp_path / "process" / "output" / "runs").iterdir())
    assert len(runs) == 1
    assert (runs[0] / "log.html").is_file()
    assert (runs[0] / "report.html").is_file()
    assert (runs[0] / "output.xml").is_file()
    assert not (runs[0] / "results.csv").exists()
    assert "Input CSV must contain at least one transaction" in result.stdout
    lines = summary(result)
    assert lines[:2] == [
        "Run stopped", "Reason:            Input CSV must contain at least one transaction"
    ]
    assert f"Output folder:     {runs[0]}" in lines


def test_unified_run_keeps_failure_screenshots_in_its_run_folder(
    tmp_path: Path, portal
) -> None:
    _, env = prepare_batch(tmp_path, portal, "one,2025-01-01,2025-01-31\n")
    portal.statuses = [500]
    result = run_unified(tmp_path, env)
    assert result.returncode != 0
    runs = list((tmp_path / "process" / "output" / "runs").iterdir())
    assert len(runs) == 1
    assert list(runs[0].glob("failure-screenshot-*.png"))


def test_unified_run_links_browser_keyword_failure_screenshot(
    tmp_path: Path, portal
) -> None:
    _, env = prepare_batch(tmp_path, portal, "one,2025-01-01,2025-01-31\n", retries=0)
    portal.page = PAGE.replace(
        '<nav><a href="/login">Login</a></nav>',
        '<nav><a href="/login">Login</a><a href="/other">Login</a></nav>',
    )
    result = run_unified(tmp_path, env)
    assert result.returncode != 0
    runs = list((tmp_path / "process" / "output" / "runs").iterdir())
    assert len(runs) == 1
    root = ET.parse(runs[0] / "output.xml").getroot()
    captures = [
        capture
        for click in root.iter("kw")
        if click.get("name") == "Click" and click.get("owner") == "Browser"
        for capture in successful_keywords(click, "Capture Failure Evidence")
    ]
    links = [
        link
        for capture in captures
        for message in capture.iter("msg")
        for link in re.findall(r'href="([^"]+\.png)"', message.text or "")
    ]
    assert links
    assert any(runs[0].joinpath(*link.split("/")).is_file() for link in links)
    assert not any(path.is_dir() for path in runs[0].iterdir())


@pytest.mark.parametrize("missing", [True, False])
def test_unified_run_reports_invalid_settings_before_robot_starts(
    tmp_path: Path, portal, missing: bool
) -> None:
    _, env = prepare_batch(tmp_path, portal, "one,2025-01-01,2025-01-31\n")
    config = tmp_path / "settings.csv"
    if missing:
        config.unlink()
    else:
        config.write_text("invalid header\n", encoding="utf-8")
    result = run_unified(tmp_path, env)
    assert result.returncode != 0
    assert "Cannot start run:" in result.stderr
    assert summary(result)[0] == "Run stopped"
    assert "Reason:            Cannot start run:" in summary(result)[1]
    assert not (tmp_path / "process" / "output").exists()
    assert portal.requests == 0


def test_unified_run_reports_unusable_output_before_robot_starts(
    tmp_path: Path, portal
) -> None:
    _, env = prepare_batch(tmp_path, portal, "one,2025-01-01,2025-01-31\n")
    output_parent = tmp_path / "process" / "output"
    output_parent.mkdir()
    (output_parent / "runs").write_text("not a directory", encoding="utf-8")
    result = run_unified(tmp_path, env)
    assert result.returncode != 0
    assert "Cannot start run: Cannot create run directory" in result.stderr
    assert list(output_parent.iterdir()) == [output_parent / "runs"]
    assert portal.requests == 0


def test_batch_continues_after_business_failure_and_downloads_each_valid_row(
    tmp_path: Path, portal
) -> None:
    result, rows = run_batch(
        tmp_path, portal,
        "first,2025-01-01,2025-01-31\n"
        "invalid,2025-02-30,2025-03-01\n"
        "last,2025-03-01,2025-03-31\n",
    )
    assert result.returncode != 0
    assert [row["status"] for row in rows] == ["success", "business_failure", "success"]
    paths = [Path(row["download_path"]) for row in rows if row["status"] == "success"]
    assert len(set(paths)) == 2
    assert [path.name for path in paths] == ["statement-001.txt", "statement-002.txt"]
    assert paths[0].parent == paths[1].parent
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}", paths[0].parent.parent.name)
    for path, row in zip(paths, (rows[0], rows[2])):
        assert f"Date Range: {row['start_date']} to {row['end_date']}" in path.read_text()
    assert not rows[1]["download_path"]
    assert [row["attempts"] for row in rows] == ["1", "0", "1"]


def test_single_statement_uses_dated_run_download_folder(tmp_path: Path, portal) -> None:
    command, env = prepare_batch(tmp_path, portal, "")
    command[-1:] = [
        "--variable", "START_DATE:2025-01-01",
        "--variable", "END_DATE:2025-01-31",
        str(ROOT / "code" / "robot" / "tasks" / "download_statement.robot"),
    ]
    result = subprocess.run(
        command, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=90
    )
    assert result.returncode == 0, result.stdout + result.stderr
    downloads = list(
        (tmp_path / "process" / "output" / "runs").glob("*/downloads/statement-001.txt")
    )
    assert len(downloads) == 1
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}", downloads[0].parent.parent.name)
    assert "Date Range: 2025-01-01 to 2025-01-31" in downloads[0].read_text()


def test_missing_dates_reach_disabled_apply_and_batch_continues(tmp_path: Path, portal) -> None:
    result, rows = run_batch(
        tmp_path, portal,
        "first,2025-01-01,2025-01-31\n"
        "missing-end,2025-03-01,\n"
        "missing-start,,2025-04-30\n"
        "last,2025-05-01,2025-05-31\n",
    )
    assert result.returncode != 0
    assert [row["status"] for row in rows] == [
        "success", "business_failure", "business_failure", "success"
    ]
    assert [row["attempts"] for row in rows] == ["1", "1", "1", "1"]
    assert all("Apply Range was disabled" in row["error"] for row in rows[1:3])
    assert not any(row["download_path"] for row in rows[1:3])
    root = ET.parse(tmp_path / "process" / "output" / "reports" / "robot" / "output.xml").getroot()
    assert len(successful_keywords(root, "Apply Demo Date Range")) == 4
    assert len(successful_keywords(root, "Download Demo Statement")) == 2
    assert len(successful_keywords(root, "Clear Demo Dates")) == 4


@pytest.mark.parametrize(
    "change",
    [
        ("apply.disabled = !complete;", "apply.disabled = true;"),
        ("${startField.value} to ${endField.value}", "${startField.value} to 2024-01-01"),
    ],
)
def test_unexpected_apply_or_selection_failure_stops_as_system_failure(
    tmp_path: Path, portal, change: tuple[str, str]
) -> None:
    portal.page = PAGE.replace(*change)
    result, rows = run_batch(tmp_path, portal, "one,2025-01-01,2025-01-31\n")
    assert result.returncode != 0
    assert [row["status"] for row in rows] == ["system_failure"]
    assert rows[0]["attempts"] == "1"
    assert not rows[0]["download_path"]
    root = ET.parse(tmp_path / "process" / "output" / "reports" / "robot" / "output.xml").getroot()
    assert not successful_keywords(root, "Download Demo Statement")


@pytest.mark.parametrize("task", ["batch", "single"])
def test_tasks_default_to_visible_browser(tmp_path: Path, portal, task: str) -> None:
    command, env = prepare_batch(tmp_path, portal, "one,2025-01-01,2025-01-31\n")
    config = tmp_path / "settings.csv"
    settings = config.read_text(encoding="utf-8").replace("demo_delay_short_seconds,1", "demo_delay_short_seconds,0")
    config.write_text(settings, encoding="utf-8")
    headless_index = command.index("HEADLESS:True")
    del command[headless_index - 1:headless_index + 1]
    if task == "single":
        command[-1:] = [
            "--variable", "START_DATE:2025-01-01",
            "--variable", "END_DATE:2025-01-31",
            str(ROOT / "code" / "robot" / "tasks" / "download_statement.robot"),
        ]
    result = subprocess.run(
        command, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=90
    )
    assert result.returncode == 0, result.stdout + result.stderr
    report = tmp_path / "process" / "output" / "reports" / "robot" / "output.xml"
    root = ET.parse(report).getroot()
    browsers = successful_keywords(root, "New Browser")
    assert len(browsers) == 1
    assert "headless=${False}" in [argument.text for argument in browsers[0].findall("arg")]


def test_batch_continues_after_statement_verification_failure(
    tmp_path: Path, portal
) -> None:
    result, rows = run_batch(
        tmp_path, portal,
        "first,2025-01-01,2025-01-31\n"
        "broken,2025-02-01,2025-02-28\n"
        "last,2025-03-01,2025-03-31\n",
    )
    assert result.returncode != 0
    assert [row["status"] for row in rows] == ["success", "system_failure", "success"]
    assert [row["attempts"] for row in rows] == ["1", "1", "1"]
    assert Path(rows[0]["download_path"]).is_file()
    assert not rows[1]["download_path"]
    assert_failure_screenshot(tmp_path, "Process Statement Attempt")


@pytest.mark.parametrize(("http_status", "delay"), [(502, 0), (503, 5), (504, 0)])
def test_temporary_http_failure_retries_in_a_new_browser_session(
    tmp_path: Path, portal, http_status: int, delay: int
) -> None:
    portal.statuses = [http_status, 200]
    result, rows = run_batch(tmp_path, portal, "one,2025-01-01,2025-01-31\n", delay=delay)
    assert result.returncode == 0, result.stdout + result.stderr
    assert rows[0]["status"] == "success"
    assert rows[0]["attempts"] == "1"
    assert portal.requests == 2
    assert portal.request_times[1] - portal.request_times[0] >= delay
    assert portal.cookies == ["", ""]
    assert "retrying" in result.stdout
    assert "1 succeeded, 0 business failures, 0 system failures" in result.stdout
    assert_failure_screenshot(tmp_path, "Ensure Portal Session")
    root = ET.parse(tmp_path / "process" / "output" / "reports" / "robot" / "output.xml").getroot()
    browser_events = [
        keyword.get("name")
        for keyword in root.iter("kw")
        if keyword.get("owner") == "Browser"
        and keyword.get("name") in {"New Browser", "Close Browser"}
        and (status := keyword.find("status")) is not None
        and status.get("status") == "PASS"
    ]
    assert browser_events == ["New Browser", "Close Browser", "New Browser", "Close Browser"]
    assert successful_keywords(root, "Close Browser")[0].findtext("arg") == "ALL"


def test_zero_retries_stops_initialization_without_assigning_a_row(tmp_path: Path, portal) -> None:
    portal.statuses = [503, 200]
    result, rows = run_batch(
        tmp_path, portal,
        "one,2025-01-01,2025-01-31\ntwo,2025-01-01,2025-01-31\n",
        retries=0,
    )
    assert result.returncode != 0
    assert rows == []
    assert portal.requests == 1
    assert "Initialization failed" in result.stdout


def test_exhausted_initialization_retries_leave_rows_unprocessed(tmp_path: Path, portal) -> None:
    portal.statuses = [503, 503, 200]
    result, rows = run_batch(tmp_path, portal, "one,2025-01-01,2025-01-31\n")
    assert result.returncode != 0
    assert rows == []
    assert portal.requests == 2
    assert "Initialization failed" in result.stdout


def test_three_consecutive_system_failures_stop_the_batch(tmp_path: Path, portal) -> None:
    portal.statuses = [200] + [503] * 4
    result, rows = run_batch(
        tmp_path, portal,
        "one,2025-02-01,2025-02-28\n"
        "invalid,2025-02-30,2025-03-01\n"
        "two,2025-01-01,2025-01-31\n"
        "three,2025-01-01,2025-01-31\n"
        "unprocessed,2025-01-01,2025-01-31\n",
    )
    assert result.returncode != 0
    assert [row["status"] for row in rows] == [
        "system_failure", "business_failure", "system_failure", "system_failure"
    ]
    assert [row["attempts"] for row in rows] == ["1", "0", "2", "2"]
    assert portal.requests == 5
    assert "Stopped after 3 consecutive system failures" in result.stdout
    assert "0 succeeded, 1 business failures, 3 system failures" in result.stdout


def test_success_resets_the_system_failure_streak(tmp_path: Path, portal) -> None:
    portal.statuses = [200, 200, 503, 503, 503, 503]
    result, rows = run_batch(
        tmp_path, portal,
        "first,2025-02-01,2025-02-28\n"
        "success,2025-03-01,2025-03-31\n"
        "broken,2025-02-01,2025-02-28\n"
        "fourth,2025-01-01,2025-01-31\n"
        "fifth,2025-01-01,2025-01-31\n"
        "unprocessed,2025-01-01,2025-01-31\n",
    )
    assert result.returncode != 0
    assert [row["transaction_id"] for row in rows] == ["first", "success", "broken", "fourth", "fifth"]
    assert [row["status"] for row in rows] == [
        "system_failure", "success", "system_failure", "system_failure", "system_failure"
    ]


@pytest.mark.parametrize(
    ("http_status", "username", "password", "expected_error"),
    [
        (403, "admin", "admin123", "Portal returned non-retryable HTTP status 403."),
        (200, "rejected", "admin123", "Demo portal rejected the supplied credentials."),
        (200, "admin", "wrong-password", "Demo portal rejected the supplied credentials."),
    ],
)
def test_permanent_failures_stop_without_retry(
    tmp_path: Path, portal, http_status: int, username: str, password: str, expected_error: str
) -> None:
    portal.statuses = [http_status]
    result, rows = run_batch(
        tmp_path, portal,
        "one,2025-01-01,2025-01-31\ntwo,2025-01-01,2025-01-31\n",
        username=username, password=password,
    )
    assert result.returncode != 0
    assert rows == []
    assert portal.requests == 1
    assert "retrying" not in result.stdout
    output = (
        tmp_path / "process" / "output" / "reports" / "robot" / "output.xml"
    ).read_text(encoding="utf-8")
    failures = [
        message.text for message in ET.fromstring(output).iter("msg")
        if message.get("level") == "FAIL"
    ]
    assert expected_error in failures
    assert password not in output


def test_missing_credentials_stop_without_opening_a_browser(tmp_path: Path, portal) -> None:
    result, rows = run_batch(
        tmp_path, portal, "one,2025-01-01,2025-01-31\n", username=""
    )
    assert result.returncode != 0
    assert rows == []
    assert portal.requests == 0
    assert "retrying" not in result.stdout
    assert "Bot_Credentials.bat" in result.stdout


def test_interrupted_run_retains_only_completed_results(tmp_path: Path, portal) -> None:
    portal.statuses = [200, 503]
    command, env = prepare_batch(
        tmp_path, portal,
        "broken,2025-02-01,2025-02-28\nnext,2025-01-01,2025-01-31\n",
        delay=30,
    )
    console_path = tmp_path / "console.txt"
    with console_path.open("w", encoding="utf-8") as console:
        process = subprocess.Popen(
            command, cwd=tmp_path, env=env, stdout=console, stderr=subprocess.STDOUT
        )
        try:
            deadline = time.monotonic() + 30
            while process.poll() is None and time.monotonic() < deadline:
                if "retrying after" in console_path.read_text(encoding="utf-8"):
                    break
                time.sleep(0.1)
            assert "retrying after" in console_path.read_text(encoding="utf-8")
            assert [row["transaction_id"] for row in read_results(tmp_path)] == ["broken"]
        finally:
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=15)
    assert process.returncode != 0
    assert [row["transaction_id"] for row in read_results(tmp_path)] == ["broken"]


@pytest.mark.skipif(
    sys.platform != "win32"
    or not (ROOT / ".venv" / "Scripts" / "python.exe").is_file()
    or not (ROOT / ".venv" / "ms-playwright").is_dir(),
    reason="The Windows launcher needs the project's .venv and installed Chromium",
)
def test_windows_launcher_reports_completed_run_despite_nonzero_exit(
    tmp_path: Path, portal
) -> None:
    _, env = prepare_batch(
        tmp_path, portal,
        "one,2025-01-01,2025-01-31\nbad,2025-02-30,2025-03-01\n",
    )
    env.pop("PYTHONPATH")
    result = subprocess.run(
        ["cmd", "/c", str(ROOT / "Bot_Run.bat"),
         "--config", str(tmp_path / "settings.csv"), "--headless"],
        cwd=tmp_path, env=env, stdin=subprocess.DEVNULL,
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode != 0
    assert summary(result)[:4] == [
        "Run completed", "Successful:        1", "Business failures: 1",
        "System failures:   0",
    ]
