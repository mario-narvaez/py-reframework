# Setup and operation

[Project overview](../README.md) | [Architecture](architecture.md) |
[Adaptation guide](adaptation-guide.md)

This guide is for operators and developers. Commands assume PowerShell on
Windows, run from the repository root, with Python 3.11 or newer and Windows
x64. The practice site has public demo credentials; use no real passwords
or personal information on it.

## Install

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

The Browser Library batteries package includes the Node.js runtime, so a
separate Node.js installation is not needed. Install Chromium:

```powershell
$env:PLAYWRIGHT_BROWSERS_PATH = (Join-Path (Get-Location) '.venv\ms-playwright')
.\.venv\Scripts\python.exe -m Browser.entry install chromium
```

Set `PLAYWRIGHT_BROWSERS_PATH` in each new terminal before running browser
automation. Installation downloads browser files. See the
[Browser Library installation guide](https://robotframework-browser.org/docs/start/installation/)
for other platforms and setup options.

Verify the tools:

```powershell
.\.venv\Scripts\python.exe -m robot --version
.\.venv\Scripts\python.exe -m pytest --version
.\.venv\Scripts\python.exe -m pip check
```

## Configuration

`process/config.csv` uses `setting,value` columns. It supplies the portal URL
and non-secret operational settings: input CSV path, output directory, maximum
retries, retry delay, download timeout, and visible-demo pacing. Paths are
resolved relative to the settings file's directory, so the sample values
below point into `process/`.

| Setting | Meaning | Valid range / sample value |
| --- | --- | --- |
| `portal_url` | Initial portal page. | HTTP(S) URL without credentials or a fragment. |
| `input_csv` | Transaction input file. | `input/transactions.csv` |
| `output_dir` | Parent directory for run folders. | `output` |
| `max_retries` | Additional attempts after the first. | 0-10; sample: 1. |
| `retry_delay_seconds` | Wait before a retry. | 0-300 seconds; sample: 5. |
| `download_timeout_seconds` | Download wait limit. | 1-300 seconds; sample: 30. |
| `demo_delay_preset` | Pacing preset for a visible browser. | `short`, `medium`, or `long`; sample: `short`. |
| `demo_delay_short_seconds` | Short demo pacing. | 0-30 seconds; sample: 1. |
| `demo_delay_medium_seconds` | Medium demo pacing. | 0-30 seconds; sample: 3. |
| `demo_delay_long_seconds` | Long demo pacing. | 0-30 seconds; sample: 5. |

The configuration loader validates the settings format, URL, paths, and
integer ranges. It resolves paths but does not check input existence or create
directories. The run command creates a run folder before Robot starts; batch
initialization then reads and validates the input and creates the results CSV.
Retry settings apply only to the batch's identified temporary errors described
below. Demo delays must be ordered
short <= medium <= long. Every setting row must be present; custom settings
files from an earlier version need the demo rows but should remove any
`portal_username` or `portal_password` rows.

### Portal credentials

Portal credentials are stored in a root `.env` file, which is ignored by Git.
To configure or update them, double-click `Bot_Credentials.bat` after setup.
The manager pre-fills saved values, masks the password by default, and lets
you show or copy either field before saving. `.env.example` documents the
required key names without containing credentials.
The file is plaintext, not encrypted. Saving uses a Git-ignored temporary file
in the same directory; an interruption may leave one behind, so protect and
remove any leftover `.env.*.tmp` files.

The bot reads both `PORTAL_USERNAME` and `PORTAL_PASSWORD` from `.env`. An
execution platform or secret manager may instead supply both variables in the
process environment; a complete process pair takes precedence over `.env`.
If only one process variable is supplied, or either value is empty, the bot
stops rather than combining sources. Configure both environment values, or
remove the partial override and use the credential manager. If the pair is
missing from both sources, the bot stops before opening a browser and directs
you to `Bot_Credentials.bat`; automation does not open a GUI automatically.
The error never contains credential values, and Browser Library's secret-input
keyword keeps them out of the Robot log.

Python callers can import `load_settings` from `py_reframework.config` and
use the returned `Settings` object. For Python commands outside pytest, make
the source directory importable in the current session:

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'code\python')
```

## Prepare input

Edit [process/input/transactions.csv](../process/input/transactions.csv), or set `input_csv`
to another CSV. The header must match exactly, with one row per transaction:

```csv
transaction_id,start_date,end_date
period-001,2025-01-01,2025-01-31
period-002,2025-02-01,2025-02-28
period-invalid,2025-03-01,
period-003,2025-04-01,2025-04-30
period-004,2025-05-01,2025-05-31
period-005,2025-06-01,2025-06-30
period-invalid-002,,2025-07-31
```

IDs must be nonempty and unique within the input. Dates must be valid
`YYYY-MM-DD` dates, with the start on or before the end. Two sample rows
deliberately have a missing date: the bot enters the available date, observes
that the website has disabled Apply Range, and records a business failure.
The website does not display an error message for this. Remove or correct
both for an all-successful run. Malformed nonempty dates and reversed ranges
are rejected before browser interaction.

## Run a batch

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'code\python')
$env:PLAYWRIGHT_BROWSERS_PATH = (Join-Path (Get-Location) '.venv\ms-playwright')
.\.venv\Scripts\python.exe -m py_reframework.run
```

The portal login comes from `.env`; see
[Portal credentials](#portal-credentials). By default, the
browser is visible so you can watch it work. To hide the browser window, add
`--headless` to the command. In this headless mode, the
browser still operates the website, downloads statements, and records results.
A visible browser uses the configured demo pacing preset;
headless runs have no added demo pacing. Browser Library's `slowMo` slows
Playwright operations, so it does not guarantee exactly one second per visible
interaction or keep the browser open at the end. This is for observation, not
reliability: readiness checks and timeouts still apply. The preset values are
project choices, not industry standards.

### Run with the launcher

On Windows, double-click `Bot_Run.bat` in the repository root after setup. It
uses `.venv\Scripts\python.exe`, sets `PYTHONPATH` and
`PLAYWRIGHT_BROWSERS_PATH`, and runs the same `py_reframework.run` command in
a console window that stays open until you press a key. It first asks how to
run:

```text
How do you want to run the bot?
  [V] Visible browser - watch it work
  [H] Headless - no browser window, faster
Press V or H:
```

Both modes perform the same steps and checks and produce the same results,
reports, and failure screenshots; headless only skips the browser window and
the demo pacing. If the launcher receives no answer, it runs with a visible
browser. Arguments are passed through and skip the question, so a shortcut or
scheduled task can run `Bot_Run.bat --headless` without waiting for input. If
the Python environment or Chromium is missing, it says so and stops.
`Bot_Credentials.bat` is separate and only opens the credential manager.

Every batch run, from the launcher or PowerShell, ends with a summary:

```text
============================================================
Run completed
  Successful:        5
  Business failures: 2
  System failures:   0
  Output folder:     C:\...\process\output\2026-12-18_10-00-00
============================================================
```

**Run completed** means every item was processed, even if some failed.
**Run stopped** shows the reason, for example an initialization failure,
a non-retryable error, or three consecutive system failures, along with the
counts recorded so far, the skipped items, and the output folder when one
was created. The exit code is nonzero in both cases when anything failed,
so use the summary, not the exit code, to tell them apart.

The batch logs in and opens Banking during initialization. For each eligible
row, it enters the dates, clicks Apply Range, checks the visible Selected
range, downloads the statement, and clears both date fields. The demo site's
Apply Range button has no action of its own, but the bot clicks it as part of
the workflow. An incomplete range cannot be clicked because the site disables
the button; the bot clears the fields and continues to the next row.

### Outputs

Downloaded text statements are the **primary output**. Each run creates a
folder under the configured output directory named with the computer's local
date and time, for example `2026-11-20_13-51-54`. Runs started in the same
second receive suffixes such as `-02` to prevent overwriting.

The batch places `results.csv` in the run folder and numbers downloads in its
`downloads` subfolder,
for example `statement-001.txt` and `statement-002.txt`. The statement
contains the requested dates and placeholder text, not actual transaction
records.

With the sample settings, a batch looks like this:

```text
process/
  input/transactions.csv
  output/
    2026-11-20_13-51-54/
      results.csv
      downloads/
        statement-001.txt
        statement-002.txt
      log.html
      report.html
      output.xml
      playwright-log.txt
      failure-screenshot-1.png  # when captured
```

The console shows the run folder and the actual `results.csv` path. Existing
output under the former `output/runs/` and `output/reports/` paths is not
automatically moved or deleted.

The run's `results.csv` is a secondary tracking report:

| Column | Meaning |
| --- | --- |
| `transaction_id`, `start_date`, `end_date` | The input row. |
| `status` | `success`, `business_failure`, `system_failure`, or `skipped`. |
| `attempts` | Processing attempts; rows rejected before browser interaction have zero. |
| `download_path` | Full path for success; empty for a recorded failure. |
| `error` | Error description for a recorded failure. |

To reduce spreadsheet formula risks, values beginning with `=`, `+`, `-`,
or `@`, including after whitespace, are prefixed with an apostrophe in the
report. Treat CSV files as untrusted when opening them in spreadsheet software.

Robot writes `output.xml`, `log.html`, and `report.html` in the same run
folder as the results and downloaded statements. Inspect `log.html` for
execution details and failure information. Each input row is a separate Robot
task named with its row number and transaction ID. Each run has its own reports.
Use `--config <path>` to choose another settings file; its `output_dir`
determines the parent folder. Calling Robot directly rather than using
`py_reframework.run` uses the legacy batch task and does not provide per-item
Robot tasks or coordinate the report and run folders.

### Failures, retries, and partial runs

- Invalid IDs, malformed dates, and reversed ranges are recorded as
  `business_failure` before browser interaction. Missing dates are entered
  on the website and recorded as a business failure when Apply Range is
  disabled. Business failures are not retried. Processing continues, but the
  run returns a nonzero exit code if any row fails.
- When the initial portal page returns HTTP 502, 503, or 504, the bot closes
  the browser, waits for the configured delay, and retries up to
  `max_retries` times in a fresh browser session. Other errors, including
  browser timeouts, are not automatically assumed to be temporary.
- If initialization retries are exhausted, the run stops without assigning
  the failure to a row. If retries are exhausted during later session
  recovery, or a downloaded statement fails the existing content check, the
  bot records `system_failure` and proceeds.
  Success resets the consecutive system-failure count; invalid business rows
  leave it unchanged. After three consecutive system failures the run stops.
  This includes content-check failures and does not prove a portal-wide outage.
- Unexpected browser errors, rejected credentials, non-retryable HTTP
  responses, and other run-wide failures stop immediately. Any recorded
  failure makes the task return a nonzero exit code, whether the batch
  finished or stopped. The final console summary reports "Run completed" or
  "Run stopped" from the recorded outcome; the Robot log provides more detail.
- Missing or malformed input, configuration errors during initialization,
  and results-write failures stop the run and may leave no row for the
  failure. Previously downloaded files and a partial report can remain,
  including a download that failed verification. Inspect them before
  rerunning.
- When a run stops and the input was loaded, remaining items are marked
  `skipped` in Robot and the CSV, with zero attempts and the stop reason.
  If results cannot be written, the run reports the write failure instead.
- The run command must load settings and create the output folder before Robot
  starts. If either step fails, it reports the error in the console and cannot
  create a Robot report. Later initialization failures are recorded in the
  run's Robot reports when Robot can write them.

New run folders prevent overwriting earlier output, but rerunning can
download the same items again. There is no durable restart, cross-run
deduplication, or multi-worker queue.

Browser Library is configured to take screenshots on its keyword failures.
Missing-date failures are captured before clearing the fields; other failures
are captured when relevant browser evidence is available. Input validation
failures have no relevant browser screenshot. Capture can fail, so do not
assume every failure has a screenshot. Reports,
screenshots, and downloaded files can contain sensitive information. Browser's
secret-input keyword avoids logging credentials during entry, but debug logs
and screenshots still require care.

## Run one statement

After setup, the single-statement task uses the same settings and login:

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'code\python')
$env:PLAYWRIGHT_BROWSERS_PATH = (Join-Path (Get-Location) '.venv\ms-playwright')
.\.venv\Scripts\python.exe -m py_reframework.run --task single `
    --start-date 2025-01-01 --end-date 2025-01-31
```

Replace the dates with a valid `YYYY-MM-DD` range. The browser is visible by
default; add `--headless` to hide it. The statement and Robot reports are
saved in the same dated run folder under the configured output directory, with
the statement in its `downloads` subfolder.
This task does not create a results CSV; inspect `log.html` for execution
details. The task returns a nonzero exit code on failure. It does not retry
automatically.

## Run tests

The Python tests include local browser integration tests. They require the
installed Chromium browser, but do not depend on the public practice site.
The mock requires the login and Banking navigation sequence for testing;
the real site's Banking page does not require login.

```powershell
$env:PLAYWRIGHT_BROWSERS_PATH = (Join-Path (Get-Location) '.venv\ms-playwright')
.\.venv\Scripts\python.exe -m pytest
```

Run the local selector checks separately:

```powershell
$env:PLAYWRIGHT_BROWSERS_PATH = (Join-Path (Get-Location) '.venv\ms-playwright')
.\.venv\Scripts\python.exe -m robot --outputdir process\output\reports\selector-tests tests\robot\selector_contract.robot
```
