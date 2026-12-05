"""The run_code worker's typing pace and checks are human_input's, and what it keeps of a script's
output leaves its answer line within what the service reads."""

import math
import re

from cloud_computer import browser_run_code
from cloud_computer.human_input import CHECK_EVERY, KeyPace

_WORKER = (browser_run_code.WORKER / "worker.mjs").read_text()


def _worker(name: str) -> list[int]:
    found = re.search(rf"^const {name} = (.+);$", _WORKER, re.M)
    assert found, f"{name} is not in worker.mjs"
    return [
        math.prod(int(factor) for factor in number.split("*"))
        for number in re.findall(r"\d[\d_ *]*", found.group(1))
    ]


def _ms(seconds: tuple[float, float]) -> list[int]:
    return [round(each * 1000) for each in seconds]


def test_the_workers_pace_is_human_inputs() -> None:
    pace = KeyPace()

    assert _worker("HOLD") == _ms(pace.hold)
    assert _worker("GAP") == _ms(pace.gap)
    assert _worker("BUDGET") == [round(pace.budget * 1000)]
    assert _worker("CHECK_EVERY") == [CHECK_EVERY]


def test_the_workers_output_and_its_largest_answer_fit_the_line_the_service_reads() -> None:
    [stdio] = _worker("STDIO_BYTES")

    assert stdio + browser_run_code.MOST_BYTES <= 2 * browser_run_code.MOST_BYTES
