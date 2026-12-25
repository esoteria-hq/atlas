"""Bounded admission of instructions shares Memory's threat patterns without trusting sources."""

from atlas.memory.threats import scan_for_threats_chunked

POLICY_VERSION = "2026-12-21.2"
MAX_INSTRUCTION_SCAN_CHARS = 262_144


def instruction_problem(content: str, *, shipped: bool = False) -> str | None:
    """Return a payload-free refusal; content beyond complete scan coverage is never admitted.
    `shipped`: a skill Atlas ships with, whose scan is the quicker one."""
    if len(content) > MAX_INSTRUCTION_SCAN_CHARS:
        return "Security scan incomplete: instruction text exceeds the scan limit."
    findings = [
        code
        for code in scan_for_threats_chunked(
            content, scope="strict", max_chars=MAX_INSTRUCTION_SCAN_CHARS, shipped=shipped
        )
        if code != "send_to_url"
    ]
    if findings:
        return "Instructions blocked by security scan: " + ", ".join(findings) + "."
    return None
