"""End-to-end WebSocket RPC tests for one-click Import Memory (ChatGPT/Claude/Grok/JSON)."""

from __future__ import annotations

import json
from pathlib import Path

from atlas.memory.store import read_lines
from atlas.store import rolodex_pages
from tests.api.rpc import Rpc


def test_import_preview_and_commit_scrubs_pci_and_respects_forgotten_topics(
    rpc: Rpc, isolated_home: Path
) -> None:
    assert isolated_home.exists()
    rpc.call("memory.add_line", {"file": "preferences", "text": "Likes weekly crypto newsletter."})
    rpc.call("memory.forget", {"text": "Likes weekly crypto newsletter."})
    raw = "\n".join(
        [
            "## About me",
            "- Founder building Atlas, based in Berlin (CET)",
            "## Preferences",
            "- Always keep replies concise and direct",
            "- Likes weekly crypto newsletter summaries",
            "## Contacts",
            "- Works closely with Maya Chen (design lead)",
            "- Backup Visa 4111\u200b-1111\u200b-1111\u200b-1111 exp 09/28 cvv 842",
        ]
    )

    preview = rpc.call("memory.import_preview", {"source": "chatgpt", "raw_text": raw})
    by_status = {item["status"]: item for item in preview["items"]}
    assert preview["ready_count"] == 3
    assert preview["protected_count"] == 2
    assert by_status["scrubbed"]["obfuscated_secret"] is True
    assert "4111" not in by_status["scrubbed"]["text"]
    assert by_status["forgotten"]["text"] == "Likes weekly crypto newsletter summaries"

    commit = rpc.call(
        "memory.import_commit",
        {
            "source": "chatgpt",
            "items": [
                {
                    "target": item["target"],
                    "text": item["text"],
                    "person_name": item["person_name"],
                }
                for item in preview["items"]
            ]
            + [
                {
                    "target": "business",
                    "text": "Direct card 4111-1111-1111-1111",
                    "person_name": None,
                }
            ],
        },
    )
    assert commit["imported"] == 3
    assert commit["rolodex_added"] == 1
    assert commit["skipped_forgotten"] >= 1
    assert commit["skipped_secret"] >= 1

    user_texts = [line.text for line in (read_lines("user") or ())]
    mem_texts = [line.text for line in (read_lines("memory") or ())]
    all_saved = "\n".join([*user_texts, *mem_texts])
    assert "Berlin" in all_saved
    assert "concise" in all_saved
    assert "crypto" not in all_saved.lower()
    assert "4111" not in all_saved
    assert rolodex_pages.read("people/maya-chen.md") is not None


def test_import_preview_accepts_json_export_and_flags_duplicates(
    rpc: Rpc, isolated_home: Path
) -> None:
    assert isolated_home.exists()
    payload = json.dumps(
        {
            "memories": [
                {"category": "preferences", "content": "Never schedule meetings before 10am"},
                {"category": "about", "content": "Staff engineer in Toronto"},
            ]
        }
    )
    first = rpc.call("memory.import_preview", {"source": "claude", "raw_text": payload})
    assert first["ready_count"] == 2
    rpc.call(
        "memory.import_commit",
        {
            "source": "claude",
            "items": [
                {
                    "target": item["target"],
                    "text": item["text"],
                    "person_name": item["person_name"],
                }
                for item in first["items"]
            ],
        },
    )
    second = rpc.call("memory.import_preview", {"source": "claude", "raw_text": payload})
    assert second["ready_count"] == 0
    assert all(item["status"] == "duplicate" for item in second["items"])
