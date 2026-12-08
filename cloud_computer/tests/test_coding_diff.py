"""P2-2: Cloud computer coding transcript step outputs are captured and bounded."""

from __future__ import annotations

from cloud_computer.coding_receipts import MOST_OUTPUT, entries


def test_entries_capture_bounded_step_output() -> None:
    repo = "/data/home/coding-jobs/job-9"
    messages = [
        {
            "info": {"role": "assistant"},
            "parts": [
                {"type": "text", "text": "Checking tests."},
                {
                    "type": "tool",
                    "tool": "bash",
                    "state": {
                        "status": "completed",
                        "input": {"command": f"pytest {repo}/tests/test_app.py"},
                        "output": (
                            f"1 passed in {repo}/tests/test_app.py\n" + ("x" * (MOST_OUTPUT + 200))
                        ),
                    },
                },
                {
                    "type": "tool",
                    "tool": "read",
                    "state": {
                        "status": "completed",
                        "input": {"file_path": f"{repo}/src/app.py"},
                    },
                },
            ],
        }
    ]

    found, cut = entries(messages, repo)

    assert not cut
    ran, read = found[0].tools
    assert ran.title == "pytest tests/test_app.py"
    assert ran.output is not None
    assert ran.output.startswith("1 passed in tests/test_app.py")
    assert len(ran.output) == MOST_OUTPUT
    assert read.output is None
