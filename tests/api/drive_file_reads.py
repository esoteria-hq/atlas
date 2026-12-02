"""Reading a published file through the desktop's RPC as its preview and Download do: made by a
chat's tool, downloaded a chunk at a time, its preview's PDF read whole, a workbook's cells."""

import base64
import io
from typing import Any

from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI


def make(fake_openai: FakeOpenAI, rpc: Rpc, made: dict[str, Any]) -> str:
    return run_tool(fake_openai, rpc, "WriteDocument", made).result["file"]["id"]


def downloaded(rpc: Rpc, file_id: str) -> tuple[bytes, str | None]:
    """The whole file as Download reads it, a chunk at a time, and how its Drive file was read."""
    content, digests = b"", set[str]()
    while True:
        chunk = rpc.call("artifact.read", {"id": file_id, "offset": len(content), "limit": 1024})
        content += base64.b64decode(chunk["data"])
        digests.add(chunk["digest"])
        assert chunk["next_offset"] == len(content) <= chunk["size"]
        if chunk["eof"]:
            assert len(digests) == 1, "every chunk is of the same read"
            return content, chunk.get("drive_state")


def previewed(rpc: Rpc, file_id: str) -> tuple[bytes, str | None]:
    first = rpc.call("artifact.preview", {"id": file_id})
    content = base64.b64decode(first["data"])
    while len(content) < first["size"]:
        chunk = rpc.call("artifact.preview", {"id": file_id, "offset": len(content)})
        content += base64.b64decode(chunk["data"])
    return content, first.get("drive_state")


def cells(workbook: bytes) -> list[list[str]]:
    import openpyxl

    sheet = openpyxl.load_workbook(io.BytesIO(workbook)).active
    assert sheet is not None
    return [["" if v is None else str(v) for v in row] for row in sheet.iter_rows(values_only=True)]
