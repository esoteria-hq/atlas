"""A login the user typed into a Secure Form, kept in the Vault unless they picked Use once
(docs/specs/2026-10-29-cloud-computer.md, The Secure Form). Saving is offered
only on a login form with one username field and a password field, while the Vault can be opened.
What will be saved is settled before anything is typed (`planned`), so a login the Vault can't take
is used once and said so, never an error after the page was filled. The values then go from memory
straight into the sealed Vault login for the form's origin (created by the Secure Form). For the
login already saved there for that username, a different password is held beside the saved one
until the run says the sign-in with it worked, so a mistyped password never replaces one that
works (`kept`; `store.vault.hold_new_password`); what comes back, and all the run is told, is
which was chosen and the login's fill references."""

import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass

from pydantic import SecretStr, ValidationError

from atlas.integrations.cloud_computer_private_fill import PrivateValue
from atlas.secure_form_fields import login_parts
from atlas.store import vault
from atlas.store.secure_forms import Saving, SecureForm
from atlas.store.vault import VaultUnavailable
from atlas.vault_entries import LoginDetails, fill_reference

_AGAIN = "Don't offer to save it again."


@dataclass(frozen=True)
class LoginSaveResult:
    saving: Saving
    words: str
    entry_id: str | None = None

    def for_the_run(self) -> dict[str, object]:
        told: dict[str, object] = {"saved": self.words}
        if self.entry_id:
            told["fill_references"] = [
                fill_reference(self.entry_id, "username"),
                fill_reference(self.entry_id, "password"),
            ]
        return told


def offers_saving(form: SecureForm) -> bool:
    return form.login and login_parts(form.fields) is not None and vault.available()


type LoginSave = LoginDetails | LoginSaveResult


def planned(
    form: SecureForm, values: Mapping[str, PrivateValue], chosen: Saving
) -> LoginSave | None:
    """Settled before the page is filled; None for a form that isn't a login. A login the Vault
    can't take is used once, saying why."""
    if not form.login:
        return None
    parts = login_parts(form.fields)
    if parts is None or not offers_saving(form):
        return LoginSaveResult("once", "Use once: nothing was saved to the Vault.")
    if chosen == "once":
        return LoginSaveResult(
            "once", f"Use once: the user chose not to save it to the Vault. {_AGAIN}"
        )
    username, passwords = parts
    typed = {_text(values[each]) for each in passwords}
    if len(typed) != 1:
        return LoginSaveResult(
            "once", "Use once: the passwords typed differ, so nothing was saved."
        )
    try:
        return LoginDetails(
            sites=[form.origin],
            username=_text(values[username]),
            password=SecretStr(typed.pop()),
            created_by="secure_form",
        )
    except ValidationError:
        # Pydantic's error words would quote the value, so only what is wrong is said.
        return LoginSaveResult(
            "once",
            "Use once: the Vault keeps a username of 1 to 320 characters and a password of up to "
            "4,096, and this one isn't, so nothing was saved.",
        )


def kept(
    database: sqlite3.Connection, form: SecureForm, plan: LoginSave | None, *, now: float
) -> LoginSaveResult | None:
    """Carry out `plan` once the page was filled; None for a form that isn't a login."""
    if plan is None or isinstance(plan, LoginSaveResult):
        return plan
    try:
        entry, held = _saved(database, plan, form.session_id, now)
    except VaultUnavailable as error:
        return LoginSaveResult("once", f"Use once: the Vault couldn't be opened ({error}).")
    said = (
        f"The Vault keeps the password saved before for this username at {form.origin} and "
        "holds the one just typed until it works: once the page shows the user signed in, say so "
        "(ReportSignedIn in a login card's sign-in, otherwise EditVaultEntry with this login's "
        f"id {entry.id} and details.signed_in true), and only then; if the sign-in fails, don't, "
        "and the saved password stays."
        if held
        else f"Saved to the Vault as the login for {form.origin}."
    )
    return LoginSaveResult(
        "vault",
        f"{said} The next sign-in there fills from it with FillVaultLogin and these fill "
        f"references. {_AGAIN}",
        entry.id,
    )


def _saved(
    database: sqlite3.Connection, login: LoginDetails, session_id: str, now: float
) -> tuple[vault.VaultEntry, bool]:
    for entry in vault.entries(database):
        saved = entry.details
        if (
            isinstance(saved, LoginDetails)
            and login.sites[0] in saved.sites
            and saved.username.casefold() == login.username.casefold()
        ):
            if saved.password.get_secret_value() == login.password.get_secret_value():
                return entry, False
            vault.hold_new_password(
                database, entry.id, login.password, session_id=session_id, now=now
            )
            return entry, True
    return vault.save_login(database, login, now=now), False


def _text(value: PrivateValue) -> str:
    return value._value  # pyright: ignore[reportPrivateUsage] - the save is where a private value is meant to be read
