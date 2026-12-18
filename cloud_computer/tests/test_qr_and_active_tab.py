"""Tests for QR-only sign-in URL extraction and active_tab_id hand-back sync."""

from __future__ import annotations

import pytest

from cloud_computer.contracts import HandBack
from cloud_computer.qr_extract import extract_signin_url_from_candidates, probe_page_qr_url


def test_extract_signin_url_unwraps_qr_image_query_and_filters_unsafe() -> None:
    assert (
        extract_signin_url_from_candidates(
            [
                "javascript:alert(1)",
                "https://chart.googleapis.com/chart?cht=qr&chl=https%3A%2F%2Faccounts.google.com%2Fsignin%2Fv2%2Fqr%3Fchallenge%3Dxyz",
            ]
        )
        == "https://accounts.google.com/signin/v2/qr?challenge=xyz"
    )
    assert extract_signin_url_from_candidates(["http://plain.example.com/qr"]) is None
    assert extract_signin_url_from_candidates(["https://user:secret@example.com/qr"]) is None


@pytest.mark.anyio
async def test_probe_page_qr_url_handles_eval_results_and_errors() -> None:
    async def ok_eval(_script: str) -> object:
        return ["https://discord.com/ra/session123"]

    async def bad_eval(_script: str) -> object:
        raise RuntimeError("detached")

    assert await probe_page_qr_url(ok_eval) == "https://discord.com/ra/session123"
    assert await probe_page_qr_url(bad_eval) is None


def test_hand_back_contract_accepts_active_tab_id() -> None:
    hb = HandBack(task_id="t-1", declined=False, active_tab_id="tab-42")
    assert hb.active_tab_id == "tab-42"
