from pathlib import Path
from unittest.mock import Mock

import py_reframework.credential_manager as credential_manager
from py_reframework.credential_store import read_portal_credentials
from py_reframework.credential_manager import CredentialManager


def test_save_writes_edited_fields_and_confirms(
    tmp_path: Path, monkeypatch
) -> None:
    dotenv_path = tmp_path / ".env"
    monkeypatch.setattr(credential_manager, "DOTENV_PATH", dotenv_path)
    confirmation = Mock()
    monkeypatch.setattr(credential_manager.messagebox, "showinfo", confirmation)

    manager = CredentialManager.__new__(CredentialManager)
    manager.root = object()
    manager.username = Mock()
    manager.username.get.return_value = "updated-user"
    manager.password = Mock()
    manager.password.get.return_value = "updated-password"

    manager.save()

    assert read_portal_credentials(dotenv_path) == (
        "updated-user",
        "updated-password",
    )
    confirmation.assert_called_once()


def test_save_rejects_empty_credentials_without_writing(
    tmp_path: Path, monkeypatch
) -> None:
    dotenv_path = tmp_path / ".env"
    saver = Mock()
    error_dialog = Mock()
    monkeypatch.setattr(credential_manager, "DOTENV_PATH", dotenv_path)
    monkeypatch.setattr(credential_manager, "save_portal_credentials", saver)
    monkeypatch.setattr(credential_manager.messagebox, "showerror", error_dialog)

    manager = CredentialManager.__new__(CredentialManager)
    manager.root = object()
    manager.username = Mock()
    manager.username.get.return_value = "updated-user"
    manager.password = Mock()
    manager.password.get.return_value = " "

    manager.save()

    saver.assert_not_called()
    error_dialog.assert_called_once()
    assert not dotenv_path.exists()


def test_password_toggle_updates_masking_and_button_label() -> None:
    manager = CredentialManager.__new__(CredentialManager)
    manager.password_visible = False
    manager.password_entry = Mock()
    manager.password_toggle = Mock()

    manager.toggle_password()

    manager.password_entry.configure.assert_called_once_with(show="")
    manager.password_toggle.configure.assert_called_once_with(text="Hide")

    manager.toggle_password()

    assert manager.password_visible is False
    manager.password_entry.configure.assert_called_with(show="*")
    manager.password_toggle.configure.assert_called_with(text="Show")
