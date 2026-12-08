"""The voice detector hears a take as it comes, 32 ms at a time: each window once, with the 64
samples before it and the state the last window left, as Silero's own wrapper runs its model."""

import numpy as np

from atlas.voice.voice_detector import VoiceDetector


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
