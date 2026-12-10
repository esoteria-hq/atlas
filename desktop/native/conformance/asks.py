"""Each platform's commands run.py fails on were the helper not to know them, as JSON, for
desktop/tests/native-contract.test.ts. A case passing on `unknown_command` covers nothing, and a
driving module's asks are its `"cmd": "<name>"` lines.

Usage: CI=1 python desktop/native/conformance/asks.py (CI set, as CI runs `paste`)
"""

import json
import re
from pathlib import Path
from typing import Any, cast

import linux_app_driving
import mac_app_driving
import windows_app_driving
import windows_app_launch
from run import ALL, APPS_PLATFORMS, CASES

UNKNOWN_COMMAND = {"ok": False, "error": "unknown_command"}
# What run.py's main() drives on each platform beside CASES; each module asks its commands itself.
DRIVERS = {
    "macos": (mac_app_driving,),
    "windows": (windows_app_driving, windows_app_launch),
    "linux": (linux_app_driving,),
}


def asks() -> dict[str, list[str]]:
    asked: dict[str, set[str]] = {platform: set() for platform in (*ALL, *APPS_PLATFORMS)}
    for _, request, check, platforms in CASES:
        try:
            line = json.loads(request)
        except ValueError:
            line = None
        command = cast(dict[str, Any], line).get("cmd") if isinstance(line, dict) else None
        if not isinstance(command, str):
            continue
        try:
            covers = not check(UNKNOWN_COMMAND)
        except (KeyError, TypeError):
            covers = True
        for platform in platforms if covers else ():
            asked[platform].add(command)
    for platform, modules in DRIVERS.items():
        for module in modules:
            source = Path(str(module.__file__)).read_text()
            asked[platform] |= set(re.findall(r'"cmd":\s*"([a-z][a-z0-9-]*)"', source))
    return {platform: sorted(found) for platform, found in asked.items()}


if __name__ == "__main__":
    print(json.dumps(asks()))
