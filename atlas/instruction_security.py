"""Bounded admission of instructions shares Memory's threat patterns without trusting sources."""

from atlas.memory.threats import MAX_CHUNKED_SCAN_CHARS, scan_for_threats_chunked

POLICY_VERSION = "2026-12-21.1"


def instruction_problem(content: str) -> str | None:
    """Return a payload-free refusal; content beyond complete scan coverage is never admitted."""
    if len(content) > MAX_CHUNKED_SCAN_CHARS:
        return "Security scan incomplete: instruction text exceeds the scan limit."
    findings = [
        code
        for code in scan_for_threats_chunked(
            content, scope="strict", max_chars=MAX_CHUNKED_SCAN_CHARS
        )
        if code != "send_to_url"
    ]
    if findings:
        return "Instructions blocked by security scan: " + ", ".join(findings) + "."
    return None
