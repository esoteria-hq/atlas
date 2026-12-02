"""A custom MCP connection, Company CRM, saved and then refused, as when its server stops taking
Atlas's sign-in: Connectors' lost custom connection (features/connectors.md, the review's fix
round). It never calls the server; `mcp.list` reads it `needs_reconnect`. `--name` and `--url`
make another (a second lost custom connection: `--name "Acme ERP" --url
https://erp.example/mcp`).

Usage, in the Linux container: infra/verify-linux/verify exec --run <run> uv run python \
    .claude/skills/verify-atlas/seed-lost-custom.py [--name <name> --url <url>]
"""

import argparse
import os
import time
from contextlib import closing

from atlas.store import connections, custom_mcp
from atlas.store.db import connect

TOOL = {"name": "find_contact", "description": "Find contacts", "input_schema": {}}


def main() -> None:
    if not os.environ.get("ATLAS_HOME", "").strip():
        raise SystemExit("Set ATLAS_HOME to a run's profile; this never writes ~/.atlas.")
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", default="Company CRM")
    parser.add_argument("--url", default="https://tools.example/mcp")
    asked = parser.parse_args()
    with closing(connect()) as database:
        saved = custom_mcp.save(
            database,
            name=asked.name,
            url=asked.url,
            auth="oauth",
            tools=[{**TOOL, "enabled": True, "digest": custom_mcp.digest(TOOL)}],
            now=time.time(),
        )
        seen = connections.find_connection(database, saved.id)
        marked = connections.mark_needs_reconnect(database, seen, "Sign in again from Connectors.")
    print({"connection_id": saved.id, "marked": marked})


if __name__ == "__main__":
    main()
