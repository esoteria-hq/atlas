import hashlib
import json

from scripts.make_app_icon import DESKTOP, LOGO_FILES


def test_the_app_ships_what_the_logo_script_makes_today():
    own = json.loads((DESKTOP / "scripts" / "brand-kit.json").read_text())["own"]
    stale = [
        file
        for file, draw in LOGO_FILES.items()
        if hashlib.sha256(draw()).hexdigest() != own[file]["sha256"]
        or hashlib.sha256((DESKTOP / file).read_bytes()).hexdigest() != own[file]["sha256"]
    ]
    assert stale == []
