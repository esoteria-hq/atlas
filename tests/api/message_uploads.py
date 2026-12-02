"""A file uploaded for a chat message, as the composer uploads one."""

import base64
import hashlib

from tests.api.rpc import Rpc

# The smallest PNG there is: one transparent pixel.
PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)


def upload(
    rpc: Rpc, session_id: str, name: str, content: bytes, media_type: str, chunk: int = 4
) -> str:
    """Send a file the way the desktop does: start, a write a chunk, finish with its digest."""
    file_id = rpc.call(
        "message_file.start",
        {"session_id": session_id, "name": name, "media_type": media_type, "size": len(content)},
    )["file_id"]
    for offset in range(0, len(content), chunk):
        data = base64.b64encode(content[offset : offset + chunk]).decode()
        rpc.call("message_file.write", {"file_id": file_id, "offset": offset, "data": data})
    sha256 = hashlib.sha256(content).hexdigest()
    rpc.call("message_file.finish", {"file_id": file_id, "sha256": sha256})
    return file_id
