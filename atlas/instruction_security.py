"""Bounded admission of instructions shares Memory's threat patterns without trusting sources."""

from atlas.memory.threats import MAX_SCAN_CHARS, scan_for_threats

POLICY_VERSION = "2026-10-17.3"


def instruction_problem(content: str) -> str | None:
    """Return a payload-free refusal; content beyond complete scan coverage is never admitted."""
    if len(content) > MAX_SCAN_CHARS:
        return "Security scan incomplete: instruction text exceeds the scan limit."
    # Naming an upload destination is guidance; task authority still decides the actual transfer.
    findings = [code for code in scan_for_threats(content, scope="strict") if code != "send_to_url"]
    if findings:
        return "Instructions blocked by security scan: " + ", ".join(findings) + "."
    return None
