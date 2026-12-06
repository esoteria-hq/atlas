"""Drive follow-up tests share a pipeline spreadsheet and the Google Drive files Atlas places."""

from typing import Any

from tests.fakes.fake_google import FakeGoogle
from tests.fakes.google_data import DriveFile

type Json = dict[str, Any]


USER = "user@example.com"
PIPELINE: Json = {
    "name": "Q4 pipeline.xlsx",
    "save_to_drive": True,
    "google_format": True,
    "sheets": [{"name": "Deals", "rows": [["Account", "Amount"], ["Acme", 120]]}],
}
CLOSE_DATES: Json = {"values": [["Close date"], ["2026-11-30"]]}


def placed_as(fake_google: FakeGoogle, google_type: str) -> list[DriveFile]:
    return [f for f in fake_google.drive(USER).files if f.mime_type == google_type]


def close_dates(file_id: str) -> Json:
    """The model's call adding a close-date column to the Sheet `file_id`."""
    return {
        "method": "sheets.spreadsheets.values.update",
        "parameters": {"spreadsheetId": file_id, "range": "Deals!C1:C2", "valueInputOption": "RAW"},
        "body": CLOSE_DATES,
        "summary": "Add a close-date column",
    }
