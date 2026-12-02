"""What an imported skill package must hold, checked against the shared rules in
`import_rules.json`: its SOURCE.json, its CHANGES.md (deletions, additions and replacements
holding), no Grok or Muse name left, every "can't do this step yet" line naming a known
capability and nothing Atlas has, and every link resolving. A Grok plugin
skill also belongs to a connector, is named for it, and keeps every captured file but its Markdown
byte-identical."""

import hashlib
import json
import posixpath
import re
from functools import cache
from pathlib import Path
from typing import Any, cast

from atlas.integrations.skill_execution import HELPER_RUNTIMES
from atlas.skills import catalog
from atlas.tools.skill_guides import connector_skills

# Provenance files hold the captured names on purpose; licences are upstream text.
_PROVENANCE = {"SOURCE.json", "CHANGES.md"}
_SKILL_LINK = re.compile(r"`([a-z0-9][a-z0-9-]*)` skills?\b")
# A link's target is a file unless it is an address with a scheme (`https:`, Muse's
# `sandbox://`), an anchor or a placeholder (`<url>`, `{field}`, a bare word such as `(link)`); a
# `#section` after the file names a place in it. A bare path starts a word, so a URL's or a longer
# name's tail isn't one ("transcripts/year", "github.com/.../templates/x"), and one ending in `*`
# is a pattern.
_FILE_LINK = re.compile(
    r"\]\(((?![a-z][a-z0-9+.-]*:|#|<|\{)[^)#\s]*[./][^)#\s]*)(?:#[^)\s]*)?\)"
    r"|`?(?<![\w./-])((?:references|scripts|templates|assets)/[\w./-]+\w)(?![\w./-]*\*)"
)
# A deletion is `- "<removed text>" — <why>`; the removed text may hold quotes of its own.
_BULLET_QUOTE = re.compile(r'^- "(.+)" — \S', re.DOTALL)
# A replacement is `- "<old>" → "<new>" — <why>`.
_REPLACEMENT = re.compile(r'^- "(.+?)" → "(.+)" — \S', re.DOTALL)
# What a source must name: a PR and path by default; a marketplace template skill, which came
# with no PR, its template, share id, creator, its name there and every template holding it (a
# skill merged into another package names the same, with `merged`).
_SOURCE_KEYS = {
    "grok-template": ("path", "template", "share_id", "creator", "skill", "appearances"),
}
# The categories a Template skill's source names, as Grok Bot's marketplace files its templates;
# Engineering since the Engineering and Product bots' skills came in for coding jobs
# (.scratch/coding-agents/issues/15-grok-bot-s-engineering-and-product-bot-skills.md).
TEMPLATE_CATEGORIES = (
    "Sales",
    "Marketing",
    "Product",
    "Design",
    "Operations",
    "Recruiting & People",
    "Personal",
    "Engineering",
)
# The origins whose captured scripts are kept byte for byte and whose capture may name a licence:
# a Grok plugin's and a marketplace template's.
_GROK_ORIGINS = {"grok-plugin", "grok-template"}

# Atlas's skills that Template skills replaced (template ticket 2), each with its successor.
REPLACED_BY_TEMPLATE = {
    "copy-editing": "edit-a-draft",
    "copywriting": "draft-for-a-channel",
    "seo": "page-audit-and-refresh-plan",
    "content-strategy": "keyword-and-question-research",
    "conversion-optimization": "site-audit",
    "competitive-research": "weekly-competitor-brief",
    "launch-planning": "launch-plan",
    "operations": "office-ops-ledger",
}


@cache
def rules() -> dict[str, Any]:
    return json.loads(Path(__file__).with_name("import_rules.json").read_text())


def imported_files(folder: Path) -> list[str] | None:
    """The package files copied from Grok Bot or Muse, as its SOURCE.json lists them; None for a
    package that imports nothing."""
    source = folder / "SOURCE.json"
    if not source.is_file():
        return None
    sources = cast(list[dict[str, Any]], json.loads(source.read_text()).get("sources", []))
    files = [
        name
        for entry in sources
        if entry.get("origin") in rules()["origins"]
        for name in entry.get("files", [])
    ]
    imports = any(entry.get("origin") in rules()["origins"] for entry in sources)
    return sorted(set(files)) if imports else None


def template_skills() -> dict[str, str]:
    """Each bundled Template skill with its category, as its SOURCE.json names them; a skill
    merged into another package doesn't make that package a Template skill."""
    return {
        skill.name: entry["category"]
        for skill in catalog.catalog()
        if skill.origin == "bundled" and (skill.directory / "SOURCE.json").is_file()
        for entry in json.loads((skill.directory / "SOURCE.json").read_text()).get("sources", [])
        if entry.get("origin") == "grok-template" and not entry.get("merged")
    }


def _plugin_sources(folder: Path) -> list[dict[str, Any]]:
    record = json.loads((folder / "SOURCE.json").read_text())
    return [e for e in record.get("sources", []) if e.get("origin") == "grok-plugin"]


def _script_sources(folder: Path) -> list[dict[str, Any]]:
    """The sources whose files other than Markdown are kept byte for byte: a Grok plugin's, and a
    marketplace template skill's, whose helper scripts moved out of its Markdown unchanged."""
    record = json.loads((folder / "SOURCE.json").read_text())
    return [e for e in record.get("sources", []) if e.get("origin") in _GROK_ORIGINS]


def verbatim(folder: Path) -> set[str]:
    """The files a Grok plugin skill or a Template skill copies byte for byte: every captured file
    but Markdown (`.md`, and Cursor's `.mdc` rule files, which are Markdown too), so scripts,
    assets and data stay as the plugin shipped them or as the template's code block held them."""
    return {
        name
        for entry in _script_sources(folder)
        for name in entry.get("files", [])
        if not name.endswith((".md", ".mdc"))
    }


def template_script_problems(folder: Path) -> list[str]:
    """A Template skill's helper script without its sha256, or no longer the bytes of the code
    block it moved from (spec.md, Helper scripts)."""
    found: list[str] = []
    for entry in _script_sources(folder):
        if entry.get("origin") != "grok-template":
            continue
        hashes: dict[str, str] = entry.get("sha256", {})
        for member in entry.get("files", []):
            if member.endswith((".md", ".mdc")) or not (folder / member).is_file():
                continue
            if member not in hashes:
                found.append(f"SOURCE.json gives no sha256 for {member}")
            elif hashlib.sha256((folder / member).read_bytes()).hexdigest() != hashes[member]:
                found.append(f"{member} isn't byte-identical to the template's code block")
    return found


def _texts(folder: Path) -> list[str]:
    """The imported files that take the copying rules' text edits."""
    files = imported_files(folder)
    return [name for name in files if name not in verbatim(folder)] if files else []


def markers(folder: Path) -> list[tuple[str, str]]:
    """Each "Atlas can't do this step yet" line in the imported files, as (file, capability)."""
    prefix = rules()["marker"]
    return [
        (name, line.strip()[len(prefix) :].rstrip("."))
        for name in _texts(folder)
        if (folder / name).is_file()
        for line in (folder / name).read_text().splitlines()
        if line.strip().startswith(prefix)
    ]


def problems(folder: Path, skills: set[str]) -> list[str]:
    """Every way the package breaks the import rules; `skills` are the names a link may name."""
    files = imported_files(folder)
    if files is None:
        return ["SOURCE.json names no Grok Bot or Muse source"]
    found = _source_problems(folder, files) + _changes_problems(folder, _texts(folder))
    found += plugin_problems(folder, files) + template_script_problems(folder)
    texts = {
        name: (folder / name).read_text()
        for name in _texts(folder)
        if name not in _PROVENANCE and (folder / name).is_file()
    }
    marked = {capability for _, capability in markers(folder)}
    found += _helper_problems(folder, marked)
    found += _marker_problems(folder)
    for name, text in texts.items():
        found += _name_problems(name, text, marked)
        found += _link_problems(folder, name, text, skills)
        found += _sibling_problems(folder, name, text)
    return found


def _marker_problems(folder: Path) -> list[str]:
    """A can't-do line naming something Atlas has (with Atlas's route) or no capability in the
    fixed list."""
    found: list[str] = []
    for name, capability in markers(folder):
        if has := has_capability(capability):
            route = rules()["capabilities_atlas_has"][has]["route"]
            found.append(f"{name}: can't-do line names {capability!r}, which Atlas has: {route}")
        elif capability not in rules()["capabilities"]:
            found.append(f"{name}: can't-do line names unknown capability {capability!r}")
    return found


def has_capability(capability: str) -> str | None:
    """The capability Atlas has that `capability` names: one whose name it is, or one of whose
    phrases it says (as whole words, in any case); None when it names nothing Atlas has."""
    has: dict[str, dict[str, Any]] = rules()["capabilities_atlas_has"]
    said = capability.lower()
    exact = [name for name in has if name.lower() == said]
    if exact:
        return exact[0]
    for name, entry in has.items():
        for phrase in entry["names"]:
            if re.search(rf"(?<!\w){re.escape(phrase.lower())}(?!\w)", said):
                return name
    return None


def bundle_problems(names: set[str]) -> list[str]:
    """Bundled skills that must not ship together: two copies of one Grok or Muse skill."""
    return [
        f"{' and '.join(rule['skills'])} both ship; Atlas keeps one copy of {rule['copy_of']}, "
        f"{rule['keep']}"
        for rule in rules()["one_copy"]
        if set(rule["skills"]) <= names
    ]


def _source_problems(folder: Path, files: list[str]) -> list[str]:
    record = json.loads((folder / "SOURCE.json").read_text())
    found = [
        f"SOURCE.json lists {name}, which the package lacks"
        for name in files
        if not (folder / name).is_file()
    ]
    for entry in record.get("sources", []):
        if entry.get("origin") not in rules()["origins"]:
            continue
        label = entry.get("path", "a source")
        found += [
            f"SOURCE.json: {label} has no {key}"
            for key in _SOURCE_KEYS.get(entry["origin"], ("pr", "path"))
            if not entry.get(key)
        ]
        if entry["origin"] == "grok-template" and entry.get("category") not in TEMPLATE_CATEGORIES:
            found.append(f"SOURCE.json: {label} names no Template skill category")
        if not entry.get("files"):
            found.append(f"SOURCE.json: {label} lists no files")
        if not entry.get("captured") and not re.search(r"\d", entry.get("product", "")):
            found.append(f"SOURCE.json: {label} has no product version or capture date")
        licence = (entry.get("licence", "") + " " + record.get("licence", "")).lower()
        # A plugin or template skill whose capture holds or names a licence names it and where
        # it was found instead.
        recovered = entry.get("origin") in _GROK_ORIGINS and entry.get("licence_from")
        if not recovered and (
            "proprietary capture" not in licence or "no licence grant" not in licence
        ):
            found.append(
                f"SOURCE.json: {label} doesn't say it is a proprietary capture "
                "with no licence grant"
            )
    return found


def _changes_problems(folder: Path, files: list[str]) -> list[str]:
    changes = folder / "CHANGES.md"
    if not changes.is_file():
        return ["no CHANGES.md"]
    sections = re.split(r"^## ", changes.read_text(), flags=re.MULTILINE)[1:]
    deleted = [s.split("\n", 1)[1] for s in sections if s.startswith("Deleted")]
    if not deleted:
        return ["CHANGES.md has no Deleted section"]
    texts = " ".join(
        " ".join((folder / name).read_text().split()) for name in files if (folder / name).is_file()
    )
    found: list[str] = []
    for body in deleted:
        bullets = _bullets(body)
        for bullet in bullets:
            quoted = _BULLET_QUOTE.match(bullet)
            if not quoted:
                found.append(
                    f"CHANGES.md: a deletion gives no quoted text and reason: {bullet[:60]!r}"
                )
            elif _said(quoted.group(1), texts):
                found.append(f"CHANGES.md: deleted text is still there: {quoted.group(1)[:60]!r}")
        if not bullets and "Nothing was deleted." not in body:
            found.append("CHANGES.md: a Deleted section lists nothing and doesn't say so")
    for section in sections:
        heading, _, body = section.partition("\n")
        if heading.strip() == "Added":
            found += _added_problems(_bullets(body), texts)
        elif heading.strip() == "Replaced":
            found += _replaced_problems(_bullets(body), texts)
    return found


def _bullets(body: str) -> list[str]:
    return [b.strip() for b in re.split(r"^(?=- )", body, flags=re.MULTILINE) if b.startswith("- ")]


def _said(quote: str, texts: str) -> bool:
    return " ".join(quote.split()) in texts


def _added_problems(bullets: list[str], texts: str) -> list[str]:
    """An added line is quoted with why (`- "<added text>" — <why>`) and is in the package. A
    bullet that quotes nothing notes a structural addition, such as Atlas's frontmatter."""
    found: list[str] = []
    for bullet in (b for b in bullets if b.startswith('- "')):
        quoted = _BULLET_QUOTE.match(bullet)
        if not quoted:
            found.append(
                f"CHANGES.md: an addition gives no quoted text and reason: {bullet[:60]!r}"
            )
        elif not _said(quoted.group(1), texts):
            found.append(f"CHANGES.md: added text isn't there: {quoted.group(1)[:60]!r}")
    return found


def _replaced_problems(bullets: list[str], texts: str) -> list[str]:
    """A replacement is `- "<old>" → "<new>" — <why>`: the old text gone, the new text there."""
    found: list[str] = []
    for bullet in bullets:
        quoted = _REPLACEMENT.match(bullet)
        if not quoted:
            found.append(
                "CHANGES.md: a replacement gives no quoted old and new text and reason: "
                f"{bullet[:60]!r}"
            )
            continue
        old, new = quoted.groups()
        if _said(old, texts):
            found.append(f"CHANGES.md: replaced text is still there: {old[:60]!r}")
        if not _said(new, texts):
            found.append(f"CHANGES.md: replacement text isn't there: {new[:60]!r}")
    return found


def plugin_problems(folder: Path, files: list[str]) -> list[str]:
    """How a Grok plugin skill breaks its own rules: its plugin or captured skill unnamed, no
    connector listing it (`skill_guides.connector_skills`), a name other than `<app>-<skill>`,
    a captured file without its sha256 or no longer byte-identical, a file the capture lacks, or
    a licence recovered from the capture that THIRD_PARTY_NOTICES.md doesn't name."""
    sources = _plugin_sources(folder)
    if not sources:
        return []
    name = str(catalog.parse((folder / "SKILL.md").read_text())["name"])
    connector = connector_skills().get(name)
    found: list[str] = []
    if connector is None:
        found.append(
            f"{name} isn't a connector skill: skill_guides.connector_skills names no connector "
            "for it"
        )
    for entry in sources:
        label = entry.get("path", "a source")
        found += [
            f"SOURCE.json: {label} names no {key}"
            for key in ("plugin", "skill")
            if not entry.get(key)
        ]
        hashes: dict[str, str] = entry.get("sha256", {})
        copied = {
            member: hashlib.sha256((folder / member).read_bytes()).hexdigest()
            for member in verbatim(folder)
            if (folder / member).is_file()
        }
        for member in entry.get("files", []):
            if member not in hashes:
                found.append(f"SOURCE.json gives no sha256 for {member}")
            elif member in copied and copied[member] != hashes[member]:
                found.append(f"{member} isn't byte-identical to the capture")
        if connector and (skill := entry.get("skill")):
            app = connector.replace("_", "-")
            expected = skill if skill == app or skill.startswith(app + "-") else f"{app}-{skill}"
            if name != expected:
                found.append(
                    f"{name} is the {connector} plugin skill {skill}, so its name is {expected}"
                )
        notices = Path(__file__).parents[2] / "THIRD_PARTY_NOTICES.md"
        if entry.get("licence_from") and str(entry.get("plugin")) not in notices.read_text():
            found.append(f"THIRD_PARTY_NOTICES.md doesn't name the plugin {entry.get('plugin')}")
    found += [
        f"{member} isn't in the capture SOURCE.json lists"
        for member in catalog.members(folder)
        if member not in files and member not in _PROVENANCE
    ]
    return found


def _helper_problems(folder: Path, marked: set[str]) -> list[str]:
    """A Grok plugin script RunSkillHelper won't run, with no can't-do line saying so."""
    if not _plugin_sources(folder) or rules()["refused_helper"] in marked:
        return []
    return [
        f"{member}: RunSkillHelper doesn't run {Path(member).suffix} helpers and no can't-do line "
        "says so"
        for member in catalog.members(folder)
        if member.startswith("scripts/") and Path(member).suffix not in HELPER_RUNTIMES
    ]


def _sibling_problems(folder: Path, name: str, text: str) -> list[str]:
    """A Grok plugin skill naming another of its plugin's skills by the plugin's name for it."""
    plugins = {str(entry.get("plugin")) for entry in _plugin_sources(folder)}
    return [
        f"{name}: names `{original}`, the plugin's name for {atlas}"
        for plugin in plugins
        for original, atlas in _plugin_names(folder.parent, plugin).items()
        if original != atlas and f"`{original}`" in text
    ]


@cache
def _plugin_names(root: Path, plugin: str) -> dict[str, str]:
    """Each skill of `plugin` among the packages in `root`: the plugin's name for it, with its
    Atlas name."""
    names: dict[str, str] = {}
    for folder in sorted(root.iterdir()):
        if not (folder / "SOURCE.json").is_file() or not (folder / "SKILL.md").is_file():
            continue
        for entry in _plugin_sources(folder):
            if entry.get("plugin") == plugin and entry.get("skill"):
                names[entry["skill"]] = str(
                    catalog.parse((folder / "SKILL.md").read_text())["name"]
                )
    return names


def _name_problems(name: str, text: str, marked: set[str]) -> list[str]:
    found: list[str] = []
    # A name a can't-do line lets stay (`GrokTheme` in the marked kit) is not then caught by a
    # shorter mapped name inside it (`Grok`).
    for old in sorted(_kept_names(marked), key=len, reverse=True):
        text = _name_pattern(old).sub(" ", text)
    for entry in rules()["mapping"]:
        # Plain English that happens to contain a mapped name ("the kit tints the box").
        said = text
        for phrase in entry.get("english", []):
            said = said.replace(phrase, "")
        for old in entry["names"]:
            if not _name_pattern(old).search(said):
                continue
            if "atlas" in entry:
                found.append(f"{name}: names {old!r}; Atlas's name is {entry['atlas']}")
            elif entry["missing"] not in marked:
                found.append(
                    f"{name}: names {old!r} with no can't-do line for {entry['missing']!r}"
                )
    return found


def _kept_names(marked: set[str]) -> list[str]:
    return [
        old
        for entry in rules()["mapping"]
        if "atlas" not in entry and entry["missing"] in marked
        for old in entry["names"]
    ]


@cache
def _name_pattern(name: str) -> re.Pattern[str]:
    start = r"(?<![\w])" if re.match(r"\w", name) else ""
    # A capital after the name joins it to the next word in code (`GrokTheme`), so only a
    # lowercase letter, digit or underscore makes it a different word.
    end = r"(?![a-z0-9_])" if name[-1].isalnum() else ""
    return re.compile(start + re.escape(name) + end)


def _link_problems(folder: Path, name: str, text: str, skills: set[str]) -> list[str]:
    missing = rules()["missing_link"]
    found: list[str] = []
    for line in text.splitlines():
        for link in _SKILL_LINK.finditer(line):
            found += _resolves(
                name, f"skill {link.group(1)}", link.group(1) in skills, line, link.end(), missing
            )
        for link in _FILE_LINK.finditer(line):
            # A Markdown link written inside a code span (`[text](url)`) shows the syntax.
            if link.group(1) and line.count("`", 0, link.start()) % 2:
                continue
            target = link.group(1) or link.group(2)
            exists = _file_exists(folder, name, target, line)
            found += _resolves(name, f"file {target}", exists, line, link.end(), missing)
    return found


def _file_exists(folder: Path, name: str, target: str, line: str) -> bool:
    """Whether a file link from the package's file `name` reaches a file or a folder of the
    package, from its root or the linking file's folder; or a file of another skill, by
    `../<skill>/` or named on the same line ("the `x` skill (`references/y.md`)")."""
    path = target.rstrip("/")
    beside = posixpath.normpath(posixpath.join(posixpath.dirname(name), path))
    inside = not path.startswith("../")
    if {path, beside} & set(catalog.members(folder)) or (inside and (folder / path).is_dir()):
        return True
    # A file of another skill: `../<skill>/<file>` from the package's root, or a file of the
    # `x` skill the same line names.
    candidates = [(other, path) for other in _SKILL_LINK.findall(line) if other != folder.name]
    if beside.startswith("../"):
        other, _, member = beside.removeprefix("../").partition("/")
        candidates.append((other, member))
    return any(
        (folder.parent / other).is_dir() and member in catalog.members(folder.parent / other)
        for other, member in candidates
    )


def _resolves(name: str, what: str, exists: bool, line: str, end: int, missing: str) -> list[str]:
    marked = line[end:].lstrip("` ").startswith(missing)
    if exists and marked:
        return [f"{name}: {what} is marked missing but exists"]
    if not exists and not marked:
        return [f"{name}: {what} doesn't resolve and isn't marked {missing}"]
    return []
