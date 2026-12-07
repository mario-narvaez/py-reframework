"""Read and safely update portal credentials stored in the project's .env file."""

import os
import tempfile
from collections.abc import Mapping
from io import StringIO
from pathlib import Path

from dotenv import dotenv_values
from dotenv.parser import parse_stream

from .exceptions import ConfigurationError

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
DOTENV_PATH = _PROJECT_ROOT / ".env"
_CREDENTIAL_NAMES = ("PORTAL_USERNAME", "PORTAL_PASSWORD")


def read_portal_credentials(path: str | Path = DOTENV_PATH) -> tuple[str, str]:
    """Return saved credentials, using empty strings for missing keys."""
    try:
        with Path(path).open(encoding="utf-8") as credentials_file:
            values = dotenv_values(stream=credentials_file, interpolate=False)
    except FileNotFoundError:
        return "", ""
    except (OSError, UnicodeError) as error:
        raise ConfigurationError(
            "Cannot read portal credentials from .env; check the file and its permissions."
        ) from error
    return (
        values.get("PORTAL_USERNAME") or "",
        values.get("PORTAL_PASSWORD") or "",
    )


def save_portal_credentials(
    path: str | Path, username: str, password: str
) -> None:
    """Atomically update the credential pair while preserving other .env entries."""
    dotenv_path = Path(path)
    temporary_path: Path | None = None
    try:
        dotenv_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with dotenv_path.open(encoding="utf-8", newline="") as existing_file:
                existing = existing_file.read()
        except FileNotFoundError:
            existing = ""

        retained = []
        for binding in parse_stream(StringIO(existing)):
            if binding.error:
                raise ConfigurationError(
                    "Cannot save portal credentials: .env contains an invalid entry."
                )
            if binding.key not in _CREDENTIAL_NAMES:
                retained.append(binding.original.string)

        content = "".join(retained)
        if content and not content.endswith(("\n", "\r")):
            content += "\n"
        for name, value in zip(_CREDENTIAL_NAMES, (username, password)):
            escaped = (
                value.replace("\\", "\\\\")
                .replace('"', '\\"')
                .replace("\n", "\\n")
                .replace("\r", "\\r")
            )
            content += f'{name}="{escaped}"\n'

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=dotenv_path.parent,
            prefix=".env.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            temporary_file.write(content)
        os.replace(temporary_path, dotenv_path)
    except (OSError, UnicodeError) as error:
        raise ConfigurationError(
            "Cannot save portal credentials to .env; check the file and its permissions."
        ) from error
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink()
            except FileNotFoundError:
                pass
            except OSError as error:
                raise ConfigurationError(
                    "Cannot clean up the temporary credentials file."
                ) from error


def resolve_portal_credentials(
    dotenv_path: str | Path = DOTENV_PATH,
    environment: Mapping[str, str] | None = None,
) -> tuple[str, str]:
    """Prefer a complete process environment pair, otherwise use the .env pair."""
    supplied_environment = os.environ if environment is None else environment
    if any(name in supplied_environment for name in _CREDENTIAL_NAMES):
        credentials = tuple(
            supplied_environment.get(name, "") for name in _CREDENTIAL_NAMES
        )
        missing = [
            name
            for name, value in zip(_CREDENTIAL_NAMES, credentials)
            if not value.strip()
        ]
        if missing:
            raise ConfigurationError(
                "Environment variables PORTAL_USERNAME and PORTAL_PASSWORD must both "
                f"be set and non-empty; {', '.join(missing)} is missing or empty. "
                "Set both variables or remove the partial override and configure "
                "credentials with Bot_Credentials.bat."
            )
        return credentials[0], credentials[1]

    credentials = read_portal_credentials(dotenv_path)
    missing = [
        name for name, value in zip(_CREDENTIAL_NAMES, credentials) if not value.strip()
    ]
    if missing:
        raise ConfigurationError(
            "Portal credentials are missing or empty in .env "
            f"({', '.join(missing)}); configure them with Bot_Credentials.bat."
        )
    return credentials
