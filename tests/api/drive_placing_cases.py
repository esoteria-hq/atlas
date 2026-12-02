"""What the Drive placing tests share (tests/api/test_drive_files_placing_*.py): the user's Drive
and the files in it by kind, the spreadsheets Atlas makes, a workbook's bytes, pages drawn for the
look, and the hooks that make a file twice or refuse the folder's lock."""

import base64
import fcntl
import io
import threading
from types import SimpleNamespace
from typing import Any

import pytest
from PIL import Image

from atlas.connections import drive_placing
from atlas.document_models import DocumentSpec, Generated
from atlas.integrations import document_runtime
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.google_data import FOLDER, GOOGLE_SHEET, DriveFile

USER = "user@example.com"
PIPELINE: dict[str, Any] = {
    "name": "Q4 pipeline.xlsx",
    "save_to_drive": True,
    "google_format": True,
    "sheets": [{"name": "Deals", "rows": [["Account", "Amount"], ["Acme", 120]]}],
}
# The same sheet with Acme's amount corrected: a new version within the same work.
CORRECTED: dict[str, Any] = {
    **PIPELINE,
    "sheets": [{"name": "Deals", "rows": [["Account", "Amount"], ["Acme", 150]]}],
}


def sheets_in(fake_google: FakeGoogle) -> list[DriveFile]:
    return placed_as(fake_google, GOOGLE_SHEET)


def placed_as(fake_google: FakeGoogle, google_type: str) -> list[DriveFile]:
    return [f for f in fake_google.drive(USER).files if f.mime_type == google_type]


def folders_in(fake_google: FakeGoogle) -> list[DriveFile]:
    return [f for f in fake_google.drive(USER).files if f.mime_type == FOLDER]


def workbook(*rows: list[Any]) -> bytes:
    import openpyxl

    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Territory"
    for row in rows:
        sheet.append(row)
    saved = io.BytesIO()
    book.save(saved)
    return saved.getvalue()


def made_twice(monkeypatch: pytest.MonkeyPatch) -> threading.Event:
    """Set once the document worker has made two files, each run's."""
    made, count, both = document_runtime.generate, [0], threading.Event()

    async def generate(spec: DocumentSpec, source: bytes, *_: object) -> Generated:
        result = await made(spec, source)
        count[0] += 1
        if count[0] == 2:
            both.set()
        return result

    monkeypatch.setattr(document_runtime, "generate", generate)
    return both


def folder_lock_refusals(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """How many times a placement found the Atlas folder's lock held by another, as it grows."""
    refused = [0]

    def flock(descriptor: int, operation: int) -> None:
        try:
            fcntl.flock(descriptor, operation)
        except BlockingIOError:
            refused[0] += 1
            raise

    held = SimpleNamespace(flock=flock, LOCK_EX=fcntl.LOCK_EX, LOCK_NB=fcntl.LOCK_NB)
    monkeypatch.setattr(drive_placing, "fcntl", held)
    return refused


def folders_asked(fake_google: FakeGoogle) -> list[object]:
    """Each folder Drive was asked to make."""
    return [
        r for r in fake_google.requests if r.method == "POST" and r.url.path == "/drive/v3/files"
    ]


def rendered_pages(monkeypatch: pytest.MonkeyPatch, pages: int = 1) -> None:
    """The document worker renders each file's pages for the visual check, as it does where
    LibreOffice is installed: `pages` of them here."""
    made = document_runtime.generate

    async def generate(spec: DocumentSpec, source: bytes, *_: object) -> Generated:
        result = await made(spec, source)
        page = io.BytesIO()
        Image.new("RGB", (40, 30), "white").save(page, format="JPEG")
        result.images = [base64.b64encode(page.getvalue()).decode()] * pages
        result.verification.pages = pages
        return result

    monkeypatch.setattr(document_runtime, "generate", generate)


FORECAST: dict[str, Any] = {
    "name": "Forecast.xlsx",
    "save_to_drive": True,
    "google_format": True,
    "sheets": [
        {
            "name": "Deals",
            "rows": [["Account", "Amount", "Weighted"], ["Acme", 120], ["Globex", 80]],
            "cells": {"C2": "=B2*0.5", "C3": "=B3*0.5"},
            "charts": [{"kind": "bar", "range": "A1:B3"}, {"kind": "pie", "range": "A1:B3"}],
        }
    ],
}
