"""Acme's website and a second email domain on its Rolodex page (ESO-546), through the engine's own
writer, as a reading would put them there: `$V seed`'s CSV gives a company its name and the domain
of its people's addresses only. Run after `$V seed` with ATLAS_HOME set to the run's home
(`verify exec` in the container), then `$V reload`."""

import os
import sys
from pathlib import Path

import yaml

from atlas.store import rolodex_pages as pages
from atlas.store.rolodex_pages import Change, write
from atlas.store.rolodex_top_block import split_page

_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile; this never writes ~/.atlas.")

PATH = "companies/acme.md"
page = pages.read(PATH)
if page is None or page.top is None:
    sys.exit(f"{PATH} isn't there: run `$V seed` first")
top = dict(page.top.fields)
top["website"] = "https://www.acme.com/"
top["domains"] = ["acme.com", "acme-eu.com"]
_, body = split_page(page.text)
text = f"---\n{yaml.safe_dump(top, sort_keys=False, allow_unicode=True)}---\n{body}"
write([Change(PATH, text, page.version)], by="atlas", why="reading")
print(f"seeded {PATH} with its website and domains")
