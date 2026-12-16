"""Tests for Auto Review payload helpers: blob summarization, MIME sniffing, and list chunking."""

import base64
import hashlib

from atlas.tools.auto_review_payloads import (
    is_safe_binary_write,
    sniff_media_type,
    split_list_chunks,
    summarize_blobs,
)


def test_summarize_blobs_collapses_large_data_uri_with_mime_size_and_sha256() -> None:
    png_bytes = b"\x89PNG\r\n\x1a\n" + (b"\x01\x02\x03\x04" * 200)
    encoded = base64.b64encode(png_bytes).decode("ascii")
    payload = {"file": f"data:image/png;base64,{encoded}", "caption": "Q4 chart"}

    summarized = summarize_blobs(payload)

    digest = hashlib.sha256(png_bytes).hexdigest()[:12]
    assert summarized["caption"] == "Q4 chart"
    assert summarized["file"] == f"[base64 omitted: image/png, {len(png_bytes)} B, sha256:{digest}]"


def test_summarize_blobs_collapses_large_raw_binary_base64_and_keeps_plain_text() -> None:
    pdf_bytes = b"%PDF-1.7\n" + (b"\x00\xff\x10\x20" * 300)
    raw_b64 = base64.b64encode(pdf_bytes).decode("ascii")
    plain_text = "This is a long ordinary email body. " * 40

    summarized = summarize_blobs({"attachment": raw_b64, "body": plain_text})

    digest = hashlib.sha256(pdf_bytes).hexdigest()[:12]
    assert summarized["body"] == plain_text
    assert summarized["attachment"] == (
        f"[base64 omitted: application/pdf, 1.2 KB, sha256:{digest}]"
    )


def test_safe_binary_write_requires_matching_magic_and_safe_extension() -> None:
    png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    elf = b"\x7fELF\x02\x01\x01\x00"

    assert sniff_media_type(png, "chart.png") == "image/png"
    assert is_safe_binary_write("/workspace/chart.png", png, "image/png") is True
    assert is_safe_binary_write("~/data.bin", png, "image/png") is False
    assert is_safe_binary_write("/workspace/fake.png", elf, "application/x-executable") is False
    assert is_safe_binary_write("/workspace/fake.png", b"\x00\x01\x02\x03", "image/png") is False


def test_split_list_chunks_splits_single_dominant_short_list_and_skips_small_lists() -> None:
    small = {"project": "ENG", "items": [{"id": i} for i in range(5)]}
    assert split_list_chunks(small) == []

    large = {"project": "ENG", "items": [{"id": i, "title": f"Task {i}"} for i in range(25)]}
    chunks = split_list_chunks(large, chunk_size=10)

    assert len(chunks) == 3
    assert [(c.start, c.end, c.total_items) for c in chunks] == [
        (0, 10, 25),
        (10, 20, 25),
        (20, 25, 25),
    ]
    assert all(c.arguments["project"] == "ENG" for c in chunks)
    assert len(chunks[2].arguments["items"]) == 5
