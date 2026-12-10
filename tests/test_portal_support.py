import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

import dotenv.main
from py_reframework.exceptions import BusinessRuleError, ConfigurationError, SystemFailure
from py_reframework import portal_support
from py_reframework.credential_store import (
    read_portal_credentials,
    resolve_portal_credentials,
    save_portal_credentials,
)
from py_reframework.portal_support import (
    load_portal_credentials,
    prepare_statement_request,
    verify_demo_statement,
)


@pytest.fixture
def config_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "settings.csv"
    path.write_text(
        "setting,value\n"
        "portal_url,https://example.com/\n"
        "input_csv,input.csv\n"
        "output_dir,output\n"
        "max_retries,2\n"
        "retry_delay_seconds,5\n"
        "download_timeout_seconds,30\n"
        "demo_delay_preset,short\n"
        "demo_delay_short_seconds,1\n"
        "demo_delay_medium_seconds,3\n"
        "demo_delay_long_seconds,5\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PORTAL_USERNAME", "demo-user")
    monkeypatch.setenv("PORTAL_PASSWORD", "demo-password")
    return path


def test_prepares_distinct_download_locations(config_path: Path) -> None:
    first = prepare_statement_request(str(config_path), "2025-01-01", "2025-01-31")
    second = prepare_statement_request(str(config_path), "2025-01-01", "2025-01-31")
    assert first["portal_url"] == "https://example.com/"
    assert first["demo_delay_seconds"] == 1
    assert first["download_path"] != second["download_path"]
    first_path = Path(first["download_path"])
    assert first_path.name == "statement-001.txt"
    assert first_path.parent.parent.parent == config_path.parent / "output"
    assert first_path.parent.is_dir()


def test_precreated_run_directory_must_exist_directly_under_output(tmp_path: Path) -> None:
    output = tmp_path / "output"
    output.mkdir()
    existing = output / "run"
    existing.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    assert portal_support.select_run_directory(output, str(existing)) == existing
    for invalid in (output / "missing", outside, output):
        with pytest.raises(SystemFailure, match="Run directory must already exist"):
            portal_support.select_run_directory(output, str(invalid))


def test_runs_started_in_same_second_do_not_overwrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class FixedClock:
        @staticmethod
        def now() -> datetime:
            return datetime(2025, 1, 1, 12, 0, 0)

    monkeypatch.setattr(portal_support, "datetime", FixedClock)
    first = portal_support.create_run_directory(tmp_path)
    (first / "results.csv").write_text("preserve", encoding="utf-8")
    second = portal_support.create_run_directory(tmp_path)
    assert first.name == "2025-01-01_12-00-00"
    assert second.name == "2025-01-01_12-00-00-02"
    assert (first / "results.csv").read_text(encoding="utf-8") == "preserve"


@pytest.mark.parametrize(
    ("start", "end"),
    [
        ("", "2025-01-01"),
        ("20250101", "2025-01-01"),
        ("2025-02-29", "2025-03-01"),
        ("2025-02-01", "2025-01-31"),
    ],
)
def test_rejects_invalid_date_ranges(config_path: Path, start: str, end: str) -> None:
    with pytest.raises(BusinessRuleError):
        prepare_statement_request(str(config_path), start, end)
    assert not (config_path.parent / "output").exists()


def test_missing_credentials_fail_before_creating_output(
    config_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PORTAL_PASSWORD")
    with pytest.raises(ConfigurationError, match="PORTAL_PASSWORD"):
        prepare_statement_request(str(config_path), "2025-01-01", "2025-01-31")
    assert not (config_path.parent / "output").exists()


def test_credentials_come_from_dotenv_when_the_environment_has_none(
    config_path: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("PORTAL_USERNAME")
    monkeypatch.delenv("PORTAL_PASSWORD")
    dotenv_path = tmp_path / ".env"
    save_portal_credentials(dotenv_path, "dotenv-user", 'pass #$ "quoted"')
    monkeypatch.setattr(portal_support, "DOTENV_PATH", dotenv_path)
    load_portal_credentials()
    assert os.environ["PORTAL_USERNAME"] == "dotenv-user"
    assert os.environ["PORTAL_PASSWORD"] == 'pass #$ "quoted"'


def test_a_complete_environment_pair_takes_precedence(
    config_path: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    dotenv_path = tmp_path / ".env"
    save_portal_credentials(dotenv_path, "dotenv-user", "dotenv-password")
    monkeypatch.setattr(portal_support, "DOTENV_PATH", dotenv_path)
    load_portal_credentials()
    assert os.environ["PORTAL_USERNAME"] == "demo-user"
    assert os.environ["PORTAL_PASSWORD"] == "demo-password"


def test_an_incomplete_environment_pair_is_not_completed_from_dotenv(
    config_path: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    dotenv_path = tmp_path / ".env"
    save_portal_credentials(dotenv_path, "dotenv-user", "dotenv-password")
    monkeypatch.setattr(portal_support, "DOTENV_PATH", dotenv_path)
    monkeypatch.setenv("PORTAL_USERNAME", "   ")
    monkeypatch.delenv("PORTAL_PASSWORD")
    with pytest.raises(
        ConfigurationError, match="PORTAL_USERNAME, PORTAL_PASSWORD is missing or empty"
    ):
        load_portal_credentials()


def test_credentials_missing_everywhere_fail_before_creating_output(
    config_path: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("PORTAL_USERNAME")
    monkeypatch.delenv("PORTAL_PASSWORD")
    monkeypatch.setattr(portal_support, "DOTENV_PATH", tmp_path / ".env")
    with pytest.raises(ConfigurationError, match="Bot_Credentials.bat") as failure:
        prepare_statement_request(str(config_path), "2025-01-01", "2025-01-31")
    assert "demo-password" not in str(failure.value)
    assert not (config_path.parent / "output").exists()


def test_saving_dotenv_credentials_preserves_other_values_and_special_characters(
    tmp_path: Path,
) -> None:
    dotenv_path = tmp_path / ".env"
    dotenv_path.write_text("OTHER_SETTING=keep-me\n", encoding="utf-8")
    username = 'user = "demo"'
    password = 'pass #$="quoted"\\tail${PATH}'

    save_portal_credentials(dotenv_path, username, password)

    assert read_portal_credentials(dotenv_path) == (username, password)
    assert "OTHER_SETTING=keep-me" in dotenv_path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "password",
    [
        r"two\\backslashes",
        r"end\\",
        "a\\'b\\\\c",
        'quoted "value" \nnext\rline ${PATH}',
        " padded password ",
    ],
)
def test_saved_credentials_round_trip_exactly(tmp_path: Path, password: str) -> None:
    dotenv_path = tmp_path / ".env"
    save_portal_credentials(dotenv_path, "user", password)

    assert read_portal_credentials(dotenv_path) == ("user", password)


def test_repeated_credential_load_preserves_whitespace(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("PORTAL_USERNAME", raising=False)
    monkeypatch.delenv("PORTAL_PASSWORD", raising=False)
    dotenv_path = tmp_path / ".env"
    save_portal_credentials(dotenv_path, " user ", " password ")
    monkeypatch.setattr(portal_support, "DOTENV_PATH", dotenv_path)

    load_portal_credentials()
    load_portal_credentials()

    assert os.environ["PORTAL_USERNAME"] == " user "
    assert os.environ["PORTAL_PASSWORD"] == " password "


def test_environment_credentials_preserve_surrounding_whitespace(tmp_path: Path) -> None:
    credentials = resolve_portal_credentials(
        tmp_path / ".env",
        {"PORTAL_USERNAME": " user ", "PORTAL_PASSWORD": " password "},
    )
    assert credentials == (" user ", " password ")


def test_save_replaces_duplicate_credentials_and_preserves_other_entries(tmp_path: Path) -> None:
    dotenv_path = tmp_path / ".env"
    dotenv_path.write_text(
        "# comment\nPORTAL_USERNAME=old\nOTHER=keep\n"
        "export PORTAL_USERNAME=duplicate\nPORTAL_PASSWORD=old\nLAST=keep",
        encoding="utf-8",
    )
    save_portal_credentials(dotenv_path, "new-user", "new-password")

    text = dotenv_path.read_text(encoding="utf-8")
    assert "# comment\nOTHER=keep\nLAST=keep\n" in text
    assert text.count("PORTAL_USERNAME=") == 1
    assert read_portal_credentials(dotenv_path) == ("new-user", "new-password")


def test_save_rejects_malformed_dotenv_without_modifying_it(tmp_path: Path) -> None:
    dotenv_path = tmp_path / ".env"
    original = "OTHER='unterminated\n"
    dotenv_path.write_text(original, encoding="utf-8")

    with pytest.raises(ConfigurationError, match="invalid entry"):
        save_portal_credentials(dotenv_path, "user", "password")

    assert dotenv_path.read_text(encoding="utf-8") == original
    assert list(tmp_path.iterdir()) == [dotenv_path]


def test_save_does_not_use_dotenv_writer_temporary_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotenv_path = tmp_path / ".env"
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))

    def fail_move(*_args: object, **_kwargs: object) -> None:
        raise OSError("simulated temporary file move failure")

    monkeypatch.setattr(dotenv.main.shutil, "move", fail_move)
    save_portal_credentials(dotenv_path, "synthetic-user", "synthetic-password")

    assert read_portal_credentials(dotenv_path) == ("synthetic-user", "synthetic-password")
    assert list(tmp_path.iterdir()) == [dotenv_path]


def test_failed_save_preserves_original_and_removes_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotenv_path = tmp_path / ".env"
    dotenv_path.write_text("OTHER=keep\n", encoding="utf-8")

    def fail_replace(
        source: str | os.PathLike[str], _destination: str | os.PathLike[str]
    ) -> None:
        assert Path(source).name.startswith(".env.")
        assert Path(source).name.endswith(".tmp")
        raise OSError("simulated replacement failure")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(ConfigurationError, match="Cannot save"):
        save_portal_credentials(dotenv_path, "synthetic-user", "synthetic-password")

    assert dotenv_path.read_text(encoding="utf-8") == "OTHER=keep\n"
    assert list(tmp_path.iterdir()) == [dotenv_path]


def test_verify_statement_content_and_wrong_dates(tmp_path: Path) -> None:
    path = tmp_path / "statement.txt"
    path.write_text(
        "BANK STATEMENT\nDate Range: 2025-01-01 to 2025-01-31\n",
        encoding="utf-8",
    )
    verify_demo_statement(str(path), "2025-01-01", "2025-01-31")
    with pytest.raises(SystemFailure, match="requested date range"):
        verify_demo_statement(str(path), "2025-02-01", "2025-02-28")
    path.write_text(
        "BANK STATEMENT\nDate Range: 2025-01-01 to 2025-01-310\n", encoding="utf-8"
    )
    with pytest.raises(SystemFailure, match="requested date range"):
        verify_demo_statement(str(path), "2025-01-01", "2025-01-31")


def test_missing_statement_is_a_system_failure(tmp_path: Path) -> None:
    with pytest.raises(SystemFailure, match="Cannot read"):
        verify_demo_statement(str(tmp_path / "missing.txt"), "2025-01-01", "2025-01-31")


def test_robot_stops_before_browser_for_invalid_date(config_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(root / "code" / "python")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "robot",
            "--output",
            "NONE",
            "--log",
            "NONE",
            "--report",
            "NONE",
            "--variable",
            f"CONFIG_FILE:{config_path}",
            "--variable",
            "START_DATE:2025-02-30",
            "--variable",
            "END_DATE:2025-03-01",
            str(root / "code" / "robot" / "tasks" / "download_statement.robot"),
        ],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode != 0
    assert "start_date must be a valid calendar date" in result.stdout
    assert not (config_path.parent / "output").exists()


def test_robot_applies_demo_pacing_only_to_visible_browsers(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    resource = root / "code" / "robot" / "resources" / "demo_portal.resource"
    resource_path = str(resource).replace("\\", "${/}")
    suite = tmp_path / "pacing.robot"
    suite.write_text(
        f"""*** Settings ***
Resource    {resource_path}

*** Test Cases ***
Visible Browser Uses The Chosen Delay
    Set Suite Variable    ${{HEADLESS}}    False
    Set Suite Variable    ${{EXPECTED_HEADLESS}}    ${{False}}
    Set Suite Variable    ${{EXPECTED_DELAY}}    3 seconds
    Open Demo Portal    https://example.com/    3

Headless Browser Has No Added Delay
    Set Suite Variable    ${{HEADLESS}}    ${{True}}
    Set Suite Variable    ${{EXPECTED_HEADLESS}}    ${{True}}
    Set Suite Variable    ${{EXPECTED_DELAY}}    not-set
    Open Demo Portal    https://example.com/    3

*** Keywords ***
New Browser
    [Arguments]    ${{browser}}    ${{headless}}    ${{slowMo}}=not-set
    Should Be Equal    ${{headless}}    ${{EXPECTED_HEADLESS}}
    Should Be Equal    ${{slowMo}}    ${{EXPECTED_DELAY}}

New Context
    [Arguments]    ${{acceptDownloads}}
    No Operation

New Page
    No Operation

Go To
    [Arguments]    ${{url}}
    RETURN    ${{200}}
""",
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.executable, "-m", "robot", "--outputdir", str(tmp_path / "robot"), str(suite)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
