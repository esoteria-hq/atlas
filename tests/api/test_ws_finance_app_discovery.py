"""Ordinary app discovery redirects financial accounts to the guarded Finance interface."""

from fastapi.testclient import TestClient

from tests.api.apollo_chat import run_tool
from tests.api.rpc import Rpc
from tests.api.test_ws_zoho_books import BooksVendor, connect_books
from tests.api.test_ws_zoho_books import books_engine as books_engine
from tests.fakes.fake_openai import FakeOpenAI


def test_books_app_search_names_finance_tools_before_and_after_connection(
    books_engine: tuple[Rpc, TestClient, BooksVendor],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, browser, vendor = books_engine
    for connected in (False, True):
        if connected:
            connect_books(rpc, browser)
        before = len(vendor.requests)
        result, _ = run_tool(
            fake_openai, rpc, "SearchAppActions", {"app": "zoho_books", "query": "invoice"}
        )
        assert result["actions"] == []
        assert "ListFinanceActions" in result["message"]
        assert result["usage_guides"]["zoho_books"] == "using-zoho-books"
        assert len(vendor.requests) == before
        refused, _ = run_tool(
            fake_openai,
            rpc,
            "RunAppAction",
            {"app": "zoho_books", "action": "customer_create", "arguments": {"name": "Acme"}},
        )
        assert "ProposeFinanceChange" in refused["error"]
        assert len(vendor.requests) == before
