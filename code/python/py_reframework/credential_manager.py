"""Desktop editor for the portal credentials stored in the project .env file."""

import tkinter as tk
from tkinter import messagebox

from .credential_store import (
    DOTENV_PATH,
    read_portal_credentials,
    save_portal_credentials,
)
from .exceptions import ConfigurationError


class CredentialManager:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Portal Credential Manager")
        self.root.resizable(False, False)

        try:
            username, password = read_portal_credentials(DOTENV_PATH)
        except ConfigurationError as error:
            messagebox.showerror("Credential file error", str(error), parent=root)
            root.destroy()
            return

        self.username = tk.StringVar(value=username)
        self.password = tk.StringVar(value=password)
        self.password_visible = False

        frame = tk.Frame(root, padx=16, pady=16)
        frame.grid(row=0, column=0, sticky="nsew")
        frame.columnconfigure(1, weight=1)

        tk.Label(frame, text="Portal username").grid(row=0, column=0, sticky="w", pady=6)
        tk.Entry(frame, textvariable=self.username, width=34).grid(
            row=0, column=1, sticky="ew", padx=8, pady=6
        )
        tk.Button(
            frame,
            text="Copy",
            command=lambda: self.copy_value(self.username, "Username"),
        ).grid(
            row=0, column=2, padx=(0, 4), pady=6
        )

        tk.Label(frame, text="Portal password").grid(row=1, column=0, sticky="w", pady=6)
        self.password_entry = tk.Entry(
            frame, textvariable=self.password, width=34, show="*"
        )
        self.password_entry.grid(row=1, column=1, sticky="ew", padx=8, pady=6)
        self.password_toggle = tk.Button(
            frame, text="Show", command=self.toggle_password
        )
        self.password_toggle.grid(
            row=1, column=2, padx=(0, 4), pady=6
        )
        tk.Button(
            frame,
            text="Copy",
            command=lambda: self.copy_value(self.password, "Password"),
        ).grid(
            row=1, column=3, pady=6
        )

        self.status = tk.StringVar()
        tk.Label(frame, textvariable=self.status, anchor="w").grid(
            row=2, column=0, columnspan=4, sticky="ew", pady=(8, 4)
        )
        tk.Button(frame, text="Save", command=self.save).grid(
            row=3, column=0, columnspan=4, pady=(8, 0)
        )

    def toggle_password(self) -> None:
        self.password_visible = not self.password_visible
        self.password_entry.configure(show="" if self.password_visible else "*")
        self.password_toggle.configure(text="Hide" if self.password_visible else "Show")

    def copy_value(self, value: tk.StringVar, label: str) -> None:
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(value.get())
            self.status.set(f"{label} copied to clipboard.")
        except tk.TclError:
            messagebox.showerror(
                "Clipboard error",
                f"Could not copy the {label.lower()}.",
                parent=self.root,
            )

    def save(self) -> None:
        username = self.username.get()
        password = self.password.get()
        if not username.strip() or not password.strip():
            messagebox.showerror(
                "Credentials required",
                "Enter both a portal username and password before saving.",
                parent=self.root,
            )
            return
        try:
            save_portal_credentials(DOTENV_PATH, username, password)
        except ConfigurationError as error:
            messagebox.showerror("Save failed", str(error), parent=self.root)
            return
        messagebox.showinfo(
            "Credentials saved",
            "Portal credentials were saved.",
            parent=self.root,
        )


def main() -> int:
    root = tk.Tk()
    CredentialManager(root)
    if not root.winfo_exists():
        return 1
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
