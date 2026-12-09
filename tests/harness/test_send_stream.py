"""Incremental extraction of SendToUser text content from streamed tool-call JSON chunks."""

from atlas.harness.send_stream import SendStreamParser


def _feed_chunks(chunks: list[str]) -> tuple[list[str], bool]:
    parser = SendStreamParser()
    deltas: list[str] = []
    retracted = False
    for chunk in chunks:
        update = parser.feed(chunk)
        if update.delta:
            deltas.append(update.delta)
        if update.retract:
            retracted = True
    return deltas, retracted


def test_streams_content_incrementally_with_default_text_type() -> None:
    chunks = ['{"con', 'tent": "On ', "it, check", "ing Acme.", '", "end_turn": false}']
    deltas, retracted = _feed_chunks(chunks)

    assert "".join(deltas) == "On it, checking Acme."
    assert len(deltas) >= 3
    assert not retracted


def test_decodes_json_escapes_and_surrogate_pairs_split_across_chunks() -> None:
    raw = r'{"type": "text", "content": "Line 1\n\"Quote\" \\ \u2014 \uD83D\uDE00"}'
    chunks = [raw[i : i + 3] for i in range(0, len(raw), 3)]
    deltas, retracted = _feed_chunks(chunks)

    assert "".join(deltas) == 'Line 1\n"Quote" \\ \u2014 😀'
    assert not retracted


def test_suppresses_streaming_when_type_widget_or_attachment_precedes_content() -> None:
    deltas, retracted = _feed_chunks(
        ['{"type": "widget", "content": "ignored", "widget": {"prompt": "Pick one"}}']
    )
    assert deltas == []
    assert not retracted

    deltas2, retracted2 = _feed_chunks(
        ['{"type": "attachment", "url": "file:///a.png", "content": "x"}']
    )
    assert deltas2 == []
    assert not retracted2


def test_retracts_when_voice_memo_or_non_text_type_arrives_after_content() -> None:
    deltas, retracted = _feed_chunks(['{"content": "Hello ', 'world", ', '"voice_memo": true}'])
    assert "".join(deltas) == "Hello world"
    assert retracted

    deltas2, retracted2 = _feed_chunks(['{"content": "Pick", ', '"type": "widget"}'])
    assert "".join(deltas2) == "Pick"
    assert retracted2


def test_ignores_nested_content_keys_inside_arrays_or_objects() -> None:
    raw = '{"images": [{"content": "nested", "url": "file:///a.png"}], "content": "Shown text"}'
    deltas, retracted = _feed_chunks([raw[i : i + 5] for i in range(0, len(raw), 5)])

    assert "".join(deltas) == "Shown text"
    assert not retracted
