"""Persistent helper session, AT-SPI2 bus, and fixture process wrappers for Linux conformance."""

from __future__ import annotations

import contextlib
import json
import os
import queue
import shutil
import subprocess
import threading
import time
from collections.abc import Generator
from pathlib import Path
from typing import IO, Any, cast

from mac_app_driving import REPLY_SECONDS, Report


def lines_of(stream: IO[bytes]) -> queue.Queue[bytes]:
    lines: queue.Queue[bytes] = queue.Queue()

    def read() -> None:
        for line in iter(stream.readline, b""):
            lines.put(line)

    threading.Thread(target=read, daemon=True).start()
    return lines


class Session:
    """One persistent Linux atlas-helper process."""

    def __init__(self, binary: str, env: dict[str, str] | None = None) -> None:
        self.process = subprocess.Popen(
            [binary],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
        )
        self.lines = lines_of(cast(IO[bytes], self.process.stdout))
        self.watch: Fixture | None = None
        self.foreground: tuple[Report, int, int | None] | None = None
        self.foreground_failed = False
        self.sequence = 0

    def ask(self, request: dict[str, Any]) -> dict[str, Any]:
        self.sequence += 1
        label = f"{self.sequence}: {request.get('cmd')}"
        if self.watch:
            self.watch.begin(label)
        reply = self._ask(request)
        if self.foreground and not self.foreground_failed:
            report, pid, expected = self.foreground
            if reply.get("via") == "events":
                time.sleep(0.04)
            after = self._ask({"cmd": "frontmost"})
            activated = self.watch.activations() if self.watch else []
            if after.get("pid") != expected or after.get("pid") == pid or activated:
                self.foreground_failed = True
                report.check(
                    "each request keeps the app in the background: first violation",
                    False,
                    {"request": label, "foreground": after, "activations": activated},
                )
        return reply

    def _ask(self, request: dict[str, Any]) -> dict[str, Any]:
        stdin = cast(IO[bytes], self.process.stdin)
        stdin.write((json.dumps(request, ensure_ascii=False) + "\n").encode())
        stdin.flush()
        deadline = time.monotonic() + REPLY_SECONDS
        while True:
            try:
                line = self.lines.get(timeout=max(0.0, deadline - time.monotonic()))
            except queue.Empty:
                return {}
            reply = cast(dict[str, Any], json.loads(line))
            if "event" not in reply:
                return reply

    def close(self) -> None:
        cast(IO[bytes], self.process.stdin).close()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()


@contextlib.contextmanager
def atspi_bus_env() -> Generator[dict[str, str]]:
    """Provides an environment with an active AT-SPI2 bus (launching a private one if needed)."""
    env = dict(os.environ)
    procs: list[subprocess.Popen[bytes]] = []
    try:
        if not env.get("AT_SPI_BUS_ADDRESS"):
            launcher = shutil.which("at-spi-bus-launcher") or "/usr/libexec/at-spi-bus-launcher"
            dbus_daemon = shutil.which("dbus-daemon")
            if dbus_daemon and Path(launcher).exists():
                daemon = subprocess.Popen(
                    [dbus_daemon, "--session", "--print-address=1", "--nofork"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                )
                procs.append(daemon)
                sess_addr = cast(IO[bytes], daemon.stdout).readline().decode().strip()
                if sess_addr:
                    env["DBUS_SESSION_BUS_ADDRESS"] = sess_addr
                    bus_proc = subprocess.Popen(
                        [launcher, "--launch-immediately"],
                        env=env,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    procs.append(bus_proc)
                    time.sleep(0.4)
        yield env
    finally:
        for proc in reversed(procs):
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


class Fixture:
    """Compiled X11 + AT-SPI2 fixture process (plus foreground anchor window)."""

    def __init__(self, binary_path: str, env: dict[str, str]) -> None:
        self.binary_path = binary_path
        self.env = env
        self.activated: list[str] = []

    def __enter__(self) -> int:
        self.process = subprocess.Popen(
            [self.binary_path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=self.env,
        )
        self.lines = lines_of(cast(IO[bytes], self.process.stdout))
        deadline = time.monotonic() + 10
        while True:
            try:
                line = (
                    self.lines.get(timeout=max(0.0, deadline - time.monotonic())).decode().strip()
                )
            except queue.Empty:
                self.__exit__()
                raise RuntimeError("Linux fixture never printed ready") from None
            if line == "ready":
                return self.process.pid
            if line.startswith("activated "):
                self.activated.append(line.removeprefix("activated "))

    def begin(self, label: str) -> None:
        stream = cast(IO[bytes], self.process.stdin)
        stream.write((label + "\n").encode())
        stream.flush()
        deadline = time.monotonic() + REPLY_SECONDS
        while True:
            try:
                line = (
                    self.lines.get(timeout=max(0.0, deadline - time.monotonic())).decode().strip()
                )
            except queue.Empty:
                raise RuntimeError("Linux fixture did not acknowledge watch label") from None
            if line == "watch " + label:
                return
            if line.startswith("activated "):
                self.activated.append(line.removeprefix("activated "))

    def activations(self) -> list[str]:
        while True:
            try:
                line = self.lines.get_nowait().decode().strip()
            except queue.Empty:
                break
            if line.startswith("activated "):
                self.activated.append(line.removeprefix("activated "))
        found, self.activated = self.activated, []
        return found

    @contextlib.contextmanager
    def copy(self) -> Generator[int]:
        proc = subprocess.Popen(
            [self.binary_path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=self.env,
        )
        try:
            lines = lines_of(cast(IO[bytes], proc.stdout))
            deadline = time.monotonic() + 10
            while lines.get(timeout=max(0.0, deadline - time.monotonic())).strip() != b"ready":
                pass
            yield proc.pid
        finally:
            cast(IO[bytes], proc.stdin).close()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    def __exit__(self, *_: object) -> None:
        cast(IO[bytes], self.process.stdin).close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
