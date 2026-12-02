"""Bounded text previews for retained files; Office content is converted as data."""

import io
import zipfile

from atlas.integrations.file_text import readable, text_of


def preview(content: bytes, media_type: str, name: str) -> tuple[str, bool]:
    kind = readable(media_type, name)
    if kind is None:
        raise ValueError("This file has no supported text preview. Download the original.")
    if name.lower().endswith((".docx", ".xlsx", ".pptx")):
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > 2000 or sum(e.file_size for e in entries) > 20_000_000:
                raise ValueError("This Office file is too large to preview safely.")
    text = text_of(content, kind)
    return text[:100_000], len(text) > 100_000
