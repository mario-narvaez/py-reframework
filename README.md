# py-reframework

**Built with Python and Robot Framework and inspired by UiPath's Robotic
Enterprise Framework (REFramework), this is a readable RPA proof of concept.**
It takes a list of date ranges, uses a practice website to download a statement
for each eligible range, and records the outcome of each processed item.

The purpose is to show how a structured automation can be **modular, easier
to understand, and more resilient**: shared lifecycle and error-handling
ideas are separated from the actions specific to the website.

The same pattern could serve as a template for other processes: use an
invoice number to find and download an invoice, a purchase order (PO) number
to check an order, a deduction or claim ID to collect details for review, or
a shipment tracking number to check delivery status. In each case, the bot
would process a list of items, produce the required output, and report what
happened.

These are **potential adaptations, not existing features**. Each would need
its own application access, business rules, actions, and tests; changing
the input alone is not enough.

> This is not UiPath REFramework or a production-ready platform. The
> downloaded statements contain dates and placeholder text, **not real
> banking transactions or structured business records**.

## See it in action

[Watch the three-minute walkthrough](https://youtu.be/bZNKkWT-FmI):
sample input, bot execution, downloaded statements, and the results CSV.
The sample input includes two deliberately incomplete date ranges, which produce
expected business failures.

## The process at a glance

In this project, a **transaction** means one row in the
[input CSV](process/input/transactions.csv): an ID, a start date, and an end
date. It does **not** mean a financial transaction. A **batch** is the list
of rows processed in one run.

```mermaid
flowchart TD
    A["Initialize<br/>Load settings and input; prepare the run<br/>Open the portal and log in"]
    B{"Another row?"}
    C["Get transaction data<br/>Take the next CSV row"]
    D["Process transaction<br/>Check the row; for an eligible range,<br/>download and check a statement"]
    E["Handle the outcome<br/>Retry selected temporary errors when applicable<br/>Record success or failure when possible"]
    F{"Continue the batch?"}
    G["End process<br/>Summarize outcomes and close the browser"]

    A --> B
    A -->|"Initialization fails"| G
    B -->|"Yes"| C
    C --> D
    D --> E
    E --> F
    F -->|"Yes"| B
    F -->|"Stop"| G
    B -->|"No"| G
```

The diagram shows the main path, not every failure branch. In particular,
some failures can stop a run before a transaction result can be recorded.

### What each stage does

1. **Initialize** prepares the run once: it validates the settings, creates a
   run folder, validates the input and creates a results report, opens the
   browser, signs in, and navigates to Banking.
2. **Get transaction data** selects the next row from the already-loaded CSV.
   The supported run command creates a Robot task for each row. There is no
   external queue or saved position for resuming a batch.
3. **Process transaction** checks the row's validation result and performs
   the work for that row. For an eligible range, the bot enters the dates,
   clicks Apply Range, checks the selected range, downloads a text statement,
   clears the fields, and checks the downloaded content.
4. **Handle the outcome** records success, a business failure, or a system
   failure, or skipped item when possible. The bot continues, retries an identified temporary
   error, or stops, depending on the problem. Error handling happens
   throughout the lifecycle, not only after processing.
5. **End process** reports the recorded counts and closes the browser when
   open. A batch with recorded failures ends with a nonzero exit code.

The downloaded statements are the **primary output**. The results CSV tracks
recorded outcomes, attempts, file paths, and errors; Robot's execution reports
provide details about each item and the run. The supported run command saves
them together in a unique folder for each run, with statements in `downloads`.

## How the modules work together

The lifecycle is project code written as Robot tasks and keywords; it is not
automatically supplied by Robot Framework. The pieces have distinct roles:

```mermaid
flowchart LR
    Input["Input CSV<br/>date ranges"] --> Python["Python libraries<br/>settings, validation,<br/>file checks, results"]
    Settings["Settings CSV<br/>non-secret settings"] --> Python
    Credentials["Local .env<br/>portal credentials"] --> Python
    Python -->|"Secret input"| Portal
    Robot["Robot suite and item tasks<br/>lifecycle and recovery"] -->|"Calls"| Python
    Python -->|"Data and validation results"| Robot
    Robot -->|"Calls"| Portal["Robot portal resource<br/>site actions and selectors"]
    Portal --> Browser["Browser Library<br/>controls Chromium"]
    Browser --> Site["Practice website"]
    Site --> Statements["Downloaded statements<br/>primary output"]
    Statements -->|"Content check"| Python
    Python --> Results["Results CSV<br/>transaction outcomes"]
    Robot --> Reports["Robot reports<br/>execution details"]
```

| Part | Responsibility |
| --- | --- |
| **Robot Framework** and the [batch workflow](code/robot/tasks/process_transactions.robot) | Run a task per item with shared initialization, recovery, and cleanup. Robot also generates execution reports. |
| **Portal resource** | Keeps the demo site's navigation, selectors, and browser actions in [one place](code/robot/resources/demo_portal.resource), separate from transaction logic. |
| **Browser Library** | Controls Chromium through Playwright so the bot can interact with the website and download files. |
| **Python libraries** | Load and validate settings and CSV rows, check downloaded content, and write results. They return data and error information to the Robot task. |
| **CSV files** | Supply the input, non-secret operator settings, and store the results. |
| **Credentials** | The ignored root `.env` stores the portal login; a complete `PORTAL_USERNAME` / `PORTAL_PASSWORD` environment pair takes precedence. |

This separation makes it easier to follow and adapt the pattern, but a new
process still needs its own requirements, actions, validation, and tests.

## Handling failures

- **Business failures** mean a row does not meet a rule. For example, a
  missing date leaves Apply Range disabled. The bot records the failure
  without retrying it and continues to the next row.
- **System failures** are technical problems. The bot retries only HTTP
  502, 503, and 504 responses when opening the initial portal page, using
  bounded attempts and delays. This can occur during initialization or
  session recovery. Other unexpected errors are not automatically retried.
- The batch stops on a non-recoverable error or after three consecutive
  recorded system failures without an intervening success. Failure
  screenshots are attempted when a browser is available, but are not
  guaranteed.

Initialization, input, or results-write failures can stop the run and leave
a partial report or no transaction result for the failure. See
[setup and operation](docs/setup-and-operation.md) for the exact
retry, stop, and partial-run rules.

## Scope and safeguards

- The [practice website](https://hash-chandra.github.io/demowebapp/) uses
  simulated sign-in; its Banking page does not actually require login.
- Use only the site's public demo credentials and fictional sample data.
  Do not enter real passwords or personal information.
- Portal credentials are stored in the ignored root `.env` and can be edited
  with [Bot_Credentials.bat](Bot_Credentials.bat). Do not commit real
  credentials. The bot does not print the password in its logs.
- Treat reports, screenshots, and downloaded files as potentially
  sensitive; the results CSV includes full local download paths.
- An interrupted batch cannot resume automatically. Rerunning can download
  an item again, even if an earlier run succeeded.
- The bot starts from [Bot_Run.bat](Bot_Run.bat) or PowerShell and shows the
  browser by default. It also supports headless mode, which the launcher
  offers as a choice at startup. The launcher ends with a "Run completed" or
  "Run stopped" summary; credentials have their own
  launcher, [Bot_Credentials.bat](Bot_Credentials.bat).

## Getting started and exploring further

| I want to... | Start here |
| --- | --- |
| Install, run, and inspect the demo | [Setup and operation](docs/setup-and-operation.md) |
| Understand the components, follow one transaction through the code, and see the failure boundaries | [Architecture](docs/architecture.md) |
| Explore possible business applications | [Business use cases](docs/use-cases.md) |
| Consider adapting the pattern to another process | [Adaptation guide](docs/adaptation-guide.md) |

Before using an adaptation with real data, people must review its
requirements, permissions, security, and test results.
