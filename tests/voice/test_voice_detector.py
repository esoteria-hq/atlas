"""The voice detector hears a take as it comes, 32 ms at a time: each window once, with the 64
samples before it and the state the last window left, as Silero's own wrapper runs its model."""

import numpy as np

from atlas.voice.voice_detector import HOLD, PAD, WINDOW, VoiceDetector, Voices


class _Model:
    """Answers each window with its count, and a state that counts the windows heard."""

    def __init__(self) -> None:
        self.feeds: list[dict[str, np.ndarray]] = []

    def run(self, _: None, feed: dict[str, np.ndarray]) -> list[np.ndarray]:
        self.feeds.append(feed)
        return [np.array([[len(self.feeds) / 10]], dtype=np.float32), feed["state"] + 1]


def test_each_32_ms_is_heard_once_with_the_samples_before_it_and_the_last_state() -> None:
    model = _Model()
    detector = VoiceDetector(model)
    samples = np.arange(1_600, dtype=np.int16)

    heard = detector.hear(samples[:1_000].tobytes()) + detector.hear(samples[1_000:].tobytes())

    assert heard == [np.float32(0.1), np.float32(0.2), np.float32(0.3)]
    scaled = samples.astype(np.float32) / 32_768
    expected = [
        np.concatenate([np.zeros(64, dtype=np.float32), scaled[:512]]),
        scaled[448:1_024],
        scaled[960:1_536],
    ]
    for feed, window in zip(model.feeds, expected, strict=True):
        assert feed["input"].shape == (1, 576)
        np.testing.assert_array_equal(feed["input"][0], window)
        assert int(feed["sr"]) == 16_000
    assert [float(feed["state"].max()) for feed in model.feeds] == [0.0, 1.0, 2.0]


class _Scores:
    """Answers each window with the next of `scores`, as the model would score a take."""

    def __init__(self, *scores: float) -> None:
        self._scores = iter(scores)

    def run(self, _: None, feed: dict[str, np.ndarray]) -> list[np.ndarray]:
        return [np.array([[next(self._scores)]], dtype=np.float32), feed["state"]]


def _heard(*scores: float) -> Voices:
    voices = Voices(VoiceDetector(_Scores(*scores)))
    voices.hear(bytes(WINDOW * len(scores)))
    return voices


def _window(at: int) -> int:
    return at * WINDOW


def test_a_click_over_the_start_mark_for_one_window_is_no_voice() -> None:
    voices = _heard(0.0, 0.0, 0.9, 0.1, *[0.0] * 40)

    assert not voices.found(0, voices.heard_to)
    assert not any(voices.only_voice(0, b"\x01" * voices.heard_to))
    assert voices.quiet_to(0) == voices.heard_to - HOLD


def test_a_slow_rise_starts_where_it_crosses_the_start_mark_and_is_heard_from_before_it() -> None:
    rise = (0.1, 0.2, 0.3, 0.35, 0.45, 0.6, 0.9, 0.9, 0.3, 0.1)
    voices = _heard(*[0.0] * 30, *rise, *[0.0] * 40)
    heard = voices.only_voice(0, b"\x01" * voices.heard_to)
    begun, ended = _window(34), _window(39)

    assert not any(heard[: begun - PAD])
    assert set(heard[begun - PAD : ended + PAD]) == {1}
    assert not any(heard[ended + PAD :])
    assert voices.quiet_to(0) == begun - HOLD


def test_a_dip_inside_a_word_over_the_end_mark_keeps_one_voice_and_one_under_it_two() -> None:
    above = _heard(0.9, 0.9, 0.3, 0.9, 0.9, 0.1, *[0.0] * 40)
    under = _heard(0.9, 0.9, 0.2, 0.9, 0.9, 0.1, *[0.0] * 40)

    assert above.only_voice(0, b"\x01" * above.heard_to)[: _window(5) + PAD] == b"\x01" * (
        _window(5) + PAD
    )
    assert under.found(_window(2), _window(3))
    for voices in (above, under):
        assert voices.quiet_to(0) == 0
        assert voices.quiet_to(voices.heard_to) == voices.heard_to - HOLD
