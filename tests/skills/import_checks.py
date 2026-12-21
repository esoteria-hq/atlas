"""What an imported skill package must hold, checked against the shared rules in
`import_rules.json`."""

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
from tests.outside_words import mapping

_PROVENANCE = {"SOURCE.json", "CHANGES.md"}
_SKILL_LINK = re.compile(r"`([a-z0-9][a-z0-9-]*)` skills?\b")
_SCHEME = r"[a-z][a-z0-9+.-]*:"
_NO_ADDRESS_ANCHOR_OR_PLACEHOLDER = rf"(?!{_SCHEME}|#|<|\{{)"
_DOTTED_OR_SLASHED_PATH = r"[^)#\s]*[./][^)#\s]*"
_PLACE_IN_IT = r"(?:#[^)\s]*)?"
_STARTS_A_WORD = r"(?<![\w./-])"
_PACKAGE_FOLDER = r"(?:references|scripts|templates|assets)/"
_NOT_A_PATTERN = r"(?![\w./-]*\*)"
_FILE_LINK = re.compile(
    rf"\]\(({_NO_ADDRESS_ANCHOR_OR_PLACEHOLDER}{_DOTTED_OR_SLASHED_PATH}){_PLACE_IN_IT}\)"
    rf"|`?{_STARTS_A_WORD}({_PACKAGE_FOLDER}[\w./-]+\w){_NOT_A_PATTERN}"
)
_SOURCE_KEYS = {
    "template": ("template", "skill", "appearances"),
}
# Engineering came with the coding jobs' skills (docs/specs/2026-11-07-engineering-skills.md).
TEMPLATE_CATEGORIES = (
    "From Grok Bot Team",
    "Sales",
    "Marketing",
    "Product",
    "Design",
    "Operations",
    "Recruiting & People",
    "Personal",
    "Engineering",
)
_MARKET_ORIGINS = {"plugin", "template"}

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
    found = json.loads(Path(__file__).with_name("import_rules.json").read_text())
    found["mapping"] += mapping()
    return found


def imported_files(folder: Path) -> list[str] | None:
    """The imported package files, as its SOURCE.json lists them; None for a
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
        if entry.get("origin") == "template" and not entry.get("merged")
    }


def _plugin_sources(folder: Path) -> list[dict[str, Any]]:
    record = json.loads((folder / "SOURCE.json").read_text())
    return [e for e in record.get("sources", []) if e.get("origin") == "plugin"]


def _script_sources(folder: Path) -> list[dict[str, Any]]:
    record = json.loads((folder / "SOURCE.json").read_text())
    return [e for e in record.get("sources", []) if e.get("origin") in _MARKET_ORIGINS]


def verbatim(folder: Path) -> set[str]:
    """The files a plugin skill or a Template skill copies byte for byte: every source file but
    Markdown."""
    return {
        name
        for entry in _script_sources(folder)
        for name in entry.get("files", [])
        if not name.endswith((".md", ".mdc"))
    }


def template_script_problems(folder: Path) -> list[str]:
    """A Template skill's helper script without its sha256, or no longer the bytes of the code
    block it moved from."""
    found: list[str] = []
    for entry in _script_sources(folder):
        if entry.get("origin") != "template":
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
        return ["SOURCE.json names no imported source"]
    found = _source_problems(folder, files)
    record = json.loads((folder / "SOURCE.json").read_text())
    if record.get("exact_copy") is True:
        body = catalog.recipe((folder / "SKILL.md").read_text(encoding="utf-8")).strip()
        for entry in cast(list[dict[str, Any]], record.get("sources", [])):
            sha_map = cast(dict[str, Any], entry.get("sha256") or {})
            expected_hash = sha_map.get("SKILL.md")
            if isinstance(expected_hash, str):
                actual = hashlib.sha256(body.encode("utf-8")).hexdigest()
                if expected_hash != actual:
                    found.append("SKILL.md body drifted from SOURCE.json sha256")
        return found
    found += plugin_problems(folder, files) + template_script_problems(folder)
    texts = {
        name: (folder / name).read_text()
        for name in _texts(folder)
        if name not in _PROVENANCE and (folder / name).is_file()
    }
    marked = {capability for _, capability in markers(folder)}
    found += _helper_problems(folder, marked)
    found += _marker_problems(folder)
    members_cache: dict[Path, set[str]] = {}
    for name, text in texts.items():
        found += _name_problems(name, text, marked)
        found += _link_problems(folder, name, text, skills, members_cache)
        found += _sibling_problems(folder, name, text)
    return found


def _marker_problems(folder: Path) -> list[str]:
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
    """Bundled skills that must not ship together: two copies of one imported skill."""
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
        label = _label(entry)
        found += [
            f"SOURCE.json: {label} has no {key}"
            for key in _SOURCE_KEYS.get(entry["origin"], ())
            if not entry.get(key)
        ]
        if entry["origin"] == "template" and entry.get("category") not in TEMPLATE_CATEGORIES:
            found.append(f"SOURCE.json: {label} names no Template skill category")
        if not entry.get("files"):
            found.append(f"SOURCE.json: {label} lists no files")
    return found


def _label(entry: dict[str, Any]) -> str:
    return "/".join(
        str(entry[key]) for key in ("plugin", "template", "skill") if entry.get(key)
    ) or str(entry["origin"])


def plugin_problems(folder: Path, files: list[str]) -> list[str]:
    """How a plugin skill breaks its own rules: its names, connector, hashes, files and licence
    notices."""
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
        label = _label(entry)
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
                found.append(f"{member} isn't byte-identical to its source")
        if connector and (skill := entry.get("skill")):
            app = connector.removesuffix("-cursor-plugin").replace("_", "-")
            expected = skill if skill == app or skill.startswith(app + "-") else f"{app}-{skill}"
            if name != expected:
                found.append(
                    f"{name} is the {connector} plugin skill {skill}, so its name is {expected}"
                )
        notices = (Path(__file__).parents[2] / "THIRD_PARTY_NOTICES.md").read_text()
        if entry.get("licence") and _repository(entry) not in notices:
            found.append(f"THIRD_PARTY_NOTICES.md doesn't name {_repository(entry)}")
    found += [
        f"{member} isn't in the source SOURCE.json lists"
        for member in catalog.members(folder)
        if member not in files and member not in _PROVENANCE
    ]
    return found


def _repository(entry: dict[str, Any]) -> str:
    return "/".join(str(entry.get("upstream", "")).split("/")[3:5])


def _helper_problems(folder: Path, marked: set[str]) -> list[str]:
    if not _plugin_sources(folder) or rules()["refused_helper"] in marked:
        return []
    return [
        f"{member}: RunSkillHelper doesn't run {Path(member).suffix} helpers and no can't-do line "
        "says so"
        for member in catalog.members(folder)
        if member.startswith("scripts/") and Path(member).suffix not in HELPER_RUNTIMES
    ]


def _sibling_problems(folder: Path, name: str, text: str) -> list[str]:
    plugins = {str(entry.get("plugin")) for entry in _plugin_sources(folder)}
    return [
        f"{name}: names `{original}`, the plugin's name for {atlas}"
        for plugin in plugins
        for original, atlas in _plugin_names(folder.parent, plugin).items()
        if original != atlas and f"`{original}`" in text
    ]


@cache
def _plugin_names(root: Path, plugin: str) -> dict[str, str]:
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
    for old in sorted(_kept_names(marked), key=len, reverse=True):
        text = _name_pattern(old).sub(" ", text)
    for entry in rules()["mapping"]:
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
    end = r"(?![a-z0-9_])" if name[-1].isalnum() else ""
    return re.compile(start + re.escape(name) + end)


def _link_problems(
    folder: Path,
    name: str,
    text: str,
    skills: set[str],
    members_cache: dict[Path, set[str]] | None = None,
) -> list[str]:
    missing = rules()["missing_link"]
    cache_map = members_cache if members_cache is not None else {}
    found: list[str] = []
    for line in text.splitlines():
        for link in _SKILL_LINK.finditer(line):
            found += _resolves(
                name, f"skill {link.group(1)}", link.group(1) in skills, line, link.end(), missing
            )
        for link in _FILE_LINK.finditer(line):
            if link.group(1) and line.count("`", 0, link.start()) % 2:
                continue
            target = link.group(1) or link.group(2)
            exists = _file_exists(folder, name, target, line, cache_map)
            found += _resolves(name, f"file {target}", exists, line, link.end(), missing)
    return found


def _cached_members(folder: Path, members_cache: dict[Path, set[str]]) -> set[str]:
    found = members_cache.get(folder)
    if found is None:
        found = set(catalog.members(folder))
        members_cache[folder] = found
    return found


def _file_exists(
    folder: Path,
    name: str,
    target: str,
    line: str,
    members_cache: dict[Path, set[str]],
) -> bool:
    path = target.rstrip("/")
    beside = posixpath.normpath(posixpath.join(posixpath.dirname(name), path))
    inside = not path.startswith("../")
    if {path, beside} & _cached_members(folder, members_cache) or (
        inside and (folder / path).is_dir()
    ):
        return True
    candidates = [(other, path) for other in _SKILL_LINK.findall(line) if other != folder.name]
    if beside.startswith("../"):
        other, _, member = beside.removeprefix("../").partition("/")
        if other not in ("", ".", ".."):
            candidates.append((other, member))
    return any(
        (folder.parent / other).is_dir()
        and member in _cached_members(folder.parent / other, members_cache)
        for other, member in candidates
    )


def _resolves(name: str, what: str, exists: bool, line: str, end: int, missing: str) -> list[str]:
    marked = line[end:].lstrip("` ").startswith(missing)
    if exists and marked:
        return [f"{name}: {what} is marked missing but exists"]
    if not exists and not marked:
        return [f"{name}: {what} doesn't resolve and isn't marked {missing}"]
    return []
