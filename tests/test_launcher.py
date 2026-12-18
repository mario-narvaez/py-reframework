"""Check how Bot_Run.bat chooses between a visible and a headless browser."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv"

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or not (VENV / "Scripts" / "python.exe").is_file(),
    reason="The Windows launcher needs the project's .venv",
)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A copy of the launcher whose run command only reports its arguments."""
    shutil.copy(ROOT / "Bot_Run.bat", tmp_path)
    scripts = tmp_path / ".venv" / "Scripts"
    scripts.mkdir(parents=True)
    shutil.copy(VENV / "Scripts" / "python.exe", scripts)
    shutil.copy(VENV / "pyvenv.cfg", tmp_path / ".venv")
    (tmp_path / ".venv" / "ms-playwright").mkdir()
    package = tmp_path / "code" / "python" / "py_reframework"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "run.py").write_text(
        "import sys\nprint('ARGS:', sys.argv[1:])\n", encoding="utf-8"
    )
    return tmp_path


def launch(project: Path, *args: str, keys: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["cmd", "/c", str(project / "Bot_Run.bat"), *args],
        input=keys, stdin=None if keys is not None else subprocess.DEVNULL,
        capture_output=True, text=True, timeout=30,
    )


def test_prompt_runs_visible_when_v_is_chosen(project: Path) -> None:
    result = launch(project, keys="V\n")
    assert "How do you want to run the bot?" in result.stdout
    assert "Running with a visible browser." in result.stdout
    assert "ARGS: []" in result.stdout


def test_prompt_runs_headless_when_h_is_chosen(project: Path) -> None:
    result = launch(project, keys="H\n")
    assert "Running headless." in result.stdout
    assert "ARGS: ['--headless']" in result.stdout


def test_prompt_falls_back_to_visible_without_an_answer(project: Path) -> None:
    result = launch(project)
    assert "Running with a visible browser." in result.stdout
    assert "ARGS: []" in result.stdout


def test_arguments_skip_the_prompt_and_pass_through(project: Path) -> None:
    result = launch(project, "--headless", "--config", "other.csv")
    assert "How do you want to run the bot?" not in result.stdout
    assert "ARGS: ['--headless', '--config', 'other.csv']" in result.stdout
