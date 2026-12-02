"""Measure direct and discovery definition load for equal configured capabilities."""

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from atlas.tools.registry import assemble_tools, definitions


def main() -> None:
    """Write reproducible static inventory; byte/4 estimates are not billed token measurements."""
    previous = os.environ.get("ATLAS_HOME")
    try:
        with tempfile.TemporaryDirectory() as home:
            os.environ["ATLAS_HOME"] = home
            rows: list[dict[str, Any]] = []
            for surface in ["chat", "compose", "proactive", "child"]:
                direct = definitions(surface)
                upfront, catalog = assemble_tools(surface)
                direct_bytes = len(json.dumps(direct, ensure_ascii=False).encode())
                upfront_bytes = len(json.dumps(upfront, ensure_ascii=False).encode())
                eager = {tool["name"] for tool in upfront}
                rows.append(
                    {
                        "surface": surface,
                        "eligible": len(catalog),
                        "upfront": len(upfront),
                        "eager": sorted(tool["name"] for tool in catalog if tool["name"] in eager),
                        "deferred": sorted(
                            tool["name"] for tool in catalog if tool["name"] not in eager
                        ),
                        "direct_bytes": direct_bytes,
                        "discovery_bytes": upfront_bytes,
                        "direct_tokens_estimate": direct_bytes // 4,
                        "discovery_tokens_estimate": upfront_bytes // 4,
                        "reduction_percent": round(100 * (1 - upfront_bytes / direct_bytes), 1),
                    }
                )
            out = Path(__file__).parent / "results" / "inventory.json"
            out.parent.mkdir(exist_ok=True)
            out.write_text(
                json.dumps(
                    {
                        "fixture": (
                            "Empty profile; optional tools follow available secret configuration."
                        ),
                        "measurement": "UTF-8 definition bytes and byte/4 token estimates.",
                        "surfaces": rows,
                    },
                    indent=2,
                )
                + "\n"
            )
            print(out)
    finally:
        if previous is None:
            os.environ.pop("ATLAS_HOME", None)
        else:
            os.environ["ATLAS_HOME"] = previous


if __name__ == "__main__":
    main()
