"""One full answer of each kind the engine reads field by field, every field set, so a field
renamed or moved here fails the engine's parse of it."""

from pydantic import BaseModel

from cloud_computer import contracts as c
from cloud_computer import contracts_browser_state as state
from cloud_computer import contracts_password_managers as managers
from cloud_computer import contracts_private_fill as private

_FILE = state.DownloadOutcome(
    attribution="unconfirmed", path="downloads/quote.pdf", name="quote.pdf", size=2048
)
_TAB = state.Tab(tab=2, url="https://acme.test/pricing", title="Pricing", current=False)

PAGE = c.Page(
    url="https://acme.test/",
    title="Acme",
    snapshot="[1] <button>Book a demo</button>",
    notice="The tab crashed and opened again.",
    dialog=state.DialogOutcome(id="dialog-1", kind="confirm", message="Leave?", state="pending"),
    new_tabs=[_TAB],
    tab_notice="Clicking opened a new tab.",
    challenge=state.Challenge(kind="captcha", detail="hCaptcha", route="mac"),
    hidden_instructions=state.HiddenInstructions(site="acme.test", count=2),
    download_status=[
        state.DownloadStatus(
            id="download-1",
            name="quote.pdf",
            state="completed",
            received=2048,
            total=2048,
            file=_FILE,
            detail="Saved.",
        )
    ],
    wait=state.WaitOutcome(matched=True, timed_out=False, loading=False, detail="Found it."),
    input=state.InputOutcome(value="Ada", matches=True, autocomplete=True, truncated=False),
    control=state.ControlOutcome(checked=True, selected=["Annual"], matches=True, detail="Ticked."),
    download_updates=[_FILE],
    time_zone="America/New_York",
    change="navigated",
)

EXAMPLES: tuple[BaseModel, ...] = (
    PAGE,
    c.Tabs(
        tabs=[
            state.Tab(tab=1, url="https://acme.test/", title="Acme", current=True),
            _TAB,
        ],
        page=PAGE,
    ),
    c.Parked(
        parked_id="parked-1",
        url="https://acme.test/contact",
        title="Contact",
        button="Send",
        fields=[state.ParkedField(label="Message", value="Hello", one_line=False)],
        picture="/9j/4AAQ",
        total="Total due today $1,296.00",
    ),
    c.SendOutcome(outcome="changed", detail="The message no longer said what the card showed."),
    private.PrivateFillReceipt(
        fields=[
            private.FieldReceipt(
                id="password",
                status="refused",
                reason="not_a_password_field",
                detail="That field isn't a password field.",
            )
        ],
        submitted=True,
    ),
    private.PrivatePreflight(
        fields=[
            private.FieldCheck(
                id="code", status="reachable", reason="one_line", detail="Fine.", one_line=True
            )
        ]
    ),
    c.CheckoutOutcome(
        outcome="declined", detail="Your card was declined.", page=PAGE, picture="/9j/4AAQ"
    ),
    managers.ManagerStatus(
        name="bitwarden", installed=True, connected=True, unlocked=False, stays_unlocked=True
    ),
    c.StorageStatus(
        used_bytes=512_000,
        limit_bytes=10_737_418_240,
        warning=True,
        free_bytes=1_073_741_824,
        total_bytes=10_737_418_240,
        pressure="soft",
        episode_id="ep-disk-1",
        largest=[c.StorageEntry(path="downloads", bytes=4_294_967_296, kind="folder")],
    ),
)
