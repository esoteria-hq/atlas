"""FakeSystemd: systemd's watchdog as the engine tells it, recorded in order."""


class FakeSystemd:
    """What the engine told systemd's watchdog (`WATCHDOG=1`, `WATCHDOG=trigger`), in order."""

    def __init__(self) -> None:
        self.told: list[str] = []

    def ping(self) -> None:
        self.told.append("WATCHDOG=1")

    def trigger(self) -> None:
        self.told.append("WATCHDOG=trigger")
