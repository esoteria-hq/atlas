"""On-demand product skill loading and explicitly requested workflow learning."""

import base64
import hashlib
import json
import os
from collections import Counter
from difflib import get_close_matches
from pathlib import Path
from typing import Any, Literal, cast

from pydantic import BaseModel, Field

from atlas.integrations import cloud_computer_files, skill_execution
from atlas.integrations.cloud_computer import CloudComputerError, NoAnswer
from atlas.skills import catalog, management
from atlas.store import work_area_rules
from atlas.tools import skill_guides, skill_retrieval, skill_sources, step_words
from atlas.tools.action_cards import ActionCard, Line
from atlas.tools.cloud_computer_asks import Stopped, ask_whole_cloud_computer, saved_secrets
from atlas.tools.computer_cards import APP
from atlas.tools.discovery import resolve_included_tools
from atlas.tools.documents import guard
from atlas.tools.instruction_parts import skill_line
from atlas.tools.registry import (
    AsItRuns,
    Effects,
    JsonObject,
    Step,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)
from atlas.tools.word_ranking import Entry, ranked

OWN_NOTES = (
    "These are your own working notes. When you tell the user about them, say what they mean in "
    "the user's words; never quote their code, field names, keys, ids or status codes."
)
skill_retrieval.register()


def _read_skill_member(
    name: str,
    member: str,
    skills: list[catalog.Skill],
    context: ToolContext,
) -> dict[str, Any]:
    try:
        loaded = catalog.load(
            name, member, context.catalog.offered, extra_roots=context.catalog.skill_roots
        )
    except UnicodeError:
        skill_obj = catalog.resolve(
            name, context.catalog.offered, extra_roots=context.catalog.skill_roots
        )
        member_bytes = catalog.snapshot(skill_obj).get(member)
        if member_bytes is None:
            raise
        return {
            **skill_obj.view(),
            "file_path": member,
            "binary": True,
            "size_bytes": len(member_bytes),
            "sha256": hashlib.sha256(member_bytes).hexdigest(),
            "content": None,
            "files": [f for f in catalog.members(skill_obj.directory) if not is_record(f)],
            "message": "This supporting file is binary and cannot be displayed as plain text.",
            "note": OWN_NOTES,
        }
    disclosed_names: list[str] = []
    if member == "SKILL.md":
        work_area_rules.skill_loaded(context.database, context.session_id, loaded["name"])
        loaded_skill = next((s for s in skills if s.id == loaded["id"]), None)
        if loaded_skill is not None and loaded_skill.include_tools:
            disclosed_names = [
                str(tool["name"])
                for tool in resolve_included_tools(loaded_skill.include_tools, context)
            ]
    return {
        **loaded,
        "content": _body(loaded["content"]) if member == "SKILL.md" else loaded["content"],
        "files": [f for f in loaded["files"] if not is_record(f)],
        **({"disclosed_tools": disclosed_names} if disclosed_names else {}),
        "note": OWN_NOTES,
    }


async def view(args: JsonObject, context: ToolContext) -> str:
    """A skill loaded by `name` (with `file_path`, one of its files), or the best `MATCHES` for
    `query`, loading none. A source-qualified id this run can't reach is refused, never
    searched."""
    name, query, file_path = args.get("name"), args.get("query"), args.get("file_path")
    if (name is None) == (query is None) or not isinstance(name or query, str):
        return tool_error("Give Skill either a name or a query.")
    if query is not None and file_path is not None:
        return tool_error("Give file_path only with a skill's name.")
    try:
        await skill_sources.refresh(context)
        skills = catalog.catalog(context.catalog.offered, extra_roots=context.catalog.skill_roots)
        if isinstance(query, str):
            return json.dumps(
                {"matches": matches(query, skills, subagent=_lists_subagent_skills(context))}
            )
        if ":" not in str(name) and not any(name in (s.id, s.name) for s in skills):
            successor = _replaced_by(str(name), skills)
            return json.dumps(
                {
                    "message": f"No skill is named {name}"
                    + (f"; {successor} replaced it." if successor else "."),
                    "matches": matches(
                        successor or str(name),
                        skills,
                        closest=successor is None,
                        subagent=_lists_subagent_skills(context),
                    ),
                }
            )
        member = str(file_path or "SKILL.md")
        if is_record(member):
            raise ValueError("Choose a member inside this skill package.")
        return json.dumps(_read_skill_member(str(name), member, skills, context))
    except (ValueError, OSError, UnicodeError) as error:
        return tool_error(str(error))


_RECORDS = frozenset({"CHANGES.md", "SOURCE.json"})


def is_record(member: str) -> bool:
    return member in _RECORDS or member.startswith("licenses/")


def _body(content: str) -> str:
    text = content.lstrip("\ufeff").replace("\r\n", "\n")
    if not text.startswith("---\n"):
        return text
    _, separator, rest = text[4:].partition("\n---")
    return rest.partition("\n")[2].lstrip("\n") if separator else text


def instructions_of(name: str) -> str:
    """A skill's SKILL.md without its frontmatter, as Skill loads it (a personal version replaces
    the bundled one), for code that pastes a skill into a side call's instructions. Raises
    ValueError or OSError when it can't be loaded."""
    return _body(str(catalog.load(name)["content"])).strip()


MATCHES = 10
_LOAD_ONE = "Call Skill with one of these names to load it."


def _replaces_in_dir(directory: Path) -> list[Any]:
    try:
        record: Any = json.loads((directory / "SOURCE.json").read_text())
    except (OSError, ValueError):
        return []
    if not isinstance(record, dict):
        return []
    replaces: Any = cast(dict[str, Any], record).get("replaces", [])
    return cast(list[Any], replaces) if isinstance(replaces, list) else []


def _replaced_by(name: str, skills: list[catalog.Skill]) -> str | None:
    bundled = [skill for skill in skills if skill.origin == "bundled"]
    if not bundled:
        return None
    shipped = catalog.SHIPPED_BUNDLED_DIR
    prefix = str(shipped) + os.sep
    if all(str(skill.directory).startswith(prefix) for skill in bundled):
        dirs = skill_guides.replaced_by_index(shipped).get(name)
        if not dirs:
            return None
        dir_set = set(dirs)
        return next((skill.name for skill in bundled if skill.directory in dir_set), None)
    for skill in bundled:
        if name in _replaces_in_dir(skill.directory):
            return skill.name
    return None


def _lists_subagent_skills(context: ToolContext) -> bool:
    return context.run.subagent or context.run.round


def _app(name: str) -> str:
    return name.removeprefix("using-").replace("-", " ") if name.startswith("using-") else name


def matches(
    words: str, skills: list[catalog.Skill], *, closest: bool = False, subagent: bool = False
) -> str:
    """The best loadable skills for `words` as the prompt lists skills, a line each, ending with how
    to load one; listed in the prompt or not."""
    loadable = [
        s
        for s in catalog.effective(skills)
        if s.enabled and not s.problem and (subagent or not s.subagent_only)
    ]
    names = [skill.name for skill in loadable]
    found = ranked(
        words,
        (
            Entry(skill.name, skill.name, skill.description, skill, (_app(skill.name),))
            for skill in loadable
        ),
        MATCHES,
        described_weight=2,
        compound=True,
    )
    if closest:
        near = get_close_matches(
            words.casefold(), sorted({name.casefold() for name in names}), n=MATCHES
        )
        suggested = [skill for name in near for skill in loadable if skill.name.casefold() == name]
        found = (suggested + [skill for skill in found if skill not in suggested])[:MATCHES]
    if not found:
        return "No skill matches these words. Try other words."
    counts = Counter(names)
    lines = [
        skill_line({"name": s.id if counts[s.name] > 1 else s.name, "description": s.description})
        for s in found
    ]
    return "\n".join([*lines, _LOAD_ONE])


def save(args: JsonObject, context: ToolContext) -> str:
    if not users_own_conversation(context):
        return tool_error(
            "Save a personal skill only at the user's request in their chat or their reply on "
            "a card."
        )
    try:
        files: Any = args.get("files", {})
        if not isinstance(files, dict) or not all(
            isinstance(k, str) and isinstance(v, str)
            for k, v in cast(dict[Any, Any], files).items()
        ):
            raise ValueError("Provide skill member names and UTF-8 contents.")
        members = cast(dict[str, str], files)
        if "SKILL.md" in members:
            given = str(catalog.parse(members["SKILL.md"])["name"])
            members = {
                **members,
                "SKILL.md": management.with_frontmatter_name(
                    members["SKILL.md"], management.saved_name(given)
                ),
            }
        encoded = {k: base64.b64encode(v.encode()).decode() for k, v in members.items()}
        identity = management.install(encoded, expected_version=args.get("expected_version"))
        return json.dumps({"message": f"Saved the user's {_words(identity)} skill. {_SAY_IT}"})
    except (ValueError, OSError) as error:
        return tool_error(str(error))


def reset(args: JsonObject, context: ToolContext) -> str:
    if (
        context.run_state.task is None
        or context.run_state.task.parent_id
        or not users_own_conversation(context)
    ):
        return tool_error(
            "Reset a personal skill only at the user's request in their chat or their reply on "
            "a card."
        )
    try:
        name = _optional_str(args.get("name"))
        personal = catalog.resolve(name, inspection=True)
        if personal.origin != "personal":
            raise ValueError(
                "This workflow already uses its default; there is no personal copy to reset."
            )
        version = args.get("expected_version")
        if not isinstance(version, str) or not version:
            raise ValueError("Inspect the personal skill before resetting it.")
        defaults = [
            skill
            for skill in catalog.catalog(extra_roots=context.catalog.skill_roots)
            if skill.name == personal.name and skill.origin != "personal"
        ]
        management.remove(personal.id, expected_version=version)
        if not defaults:
            return json.dumps(
                {"message": f"Removed the user's {_words(personal.id)} skill. {_SAY_IT}"}
            )
        return json.dumps(
            {
                "message": "Removed the user's own way of doing it; Atlas's own applies again from"
                f" the next run. {_SAY_IT}"
            }
        )
    except (ValueError, OSError) as error:
        return tool_error(str(error))


_SAY_IT = (
    "Tell the user in one line, in their words, what Atlas will now do differently; never show"
    " them the skill's name as code or its id."
)


def _words(identity: str) -> str:
    return identity.rpartition(":")[2].replace("-", " ")


def _kept_frontmatter(name: str, context: ToolContext) -> str:
    try:
        current = catalog.load(management.saved_name(name), extra_roots=context.catalog.skill_roots)
        front = catalog.parse(str(current["content"]))
    except (ValueError, OSError, UnicodeError):
        return ""
    return "".join(
        f"{key}: {json.dumps(value, ensure_ascii=False)}\n"
        for key, value in front.items()
        if key not in ("name", "description")
    )


def users_own_conversation(context: ToolContext) -> bool:
    return context.run_state.task is not None and context.run.kind.own_conversation


def _optional_str(value: object) -> str:
    return value if isinstance(value, str) else ""


def _skill_markdown(args: JsonObject, context: ToolContext) -> tuple[str | None, str | None]:
    name = _optional_str(args.get("name")) or _optional_str(args.get("id")).removeprefix(
        "personal:"
    )
    description = args.get("description")
    if not name.strip():
        return None, tool_error("Give the skill's name to write it.")
    if not isinstance(description, str) or not description.strip():
        return None, tool_error("Give the skill's one-line description to write it.")
    return (
        f"---\nname: {json.dumps(name)}\ndescription: {json.dumps(description)}\n"
        f"{_kept_frontmatter(name, context)}---\n\n{args['body']}"
    ), None


def update(args: JsonObject, context: ToolContext) -> str:
    """UpdateSkill: write (save or rewrite) or delete one of the user's own skills."""
    action = args.get("action")
    if action is None:
        action = "write" if args.get("files") is not None else "delete"
    if action == "delete":
        target = _optional_str(args.get("id")) or _optional_str(args.get("name"))
        return reset({**args, "name": target}, context)
    if action != "write":
        return tool_error("Choose write or delete.")
    raw_files: Any = args.get("files")
    files: Any = {} if raw_files is None else raw_files
    if not isinstance(files, dict):
        return tool_error("Provide skill member names and UTF-8 contents.")
    members = dict(cast(dict[str, Any], files))
    if args.get("body") is not None:
        markdown, error = _skill_markdown(args, context)
        if error is not None or markdown is None:
            return error or tool_error("Give the skill's name to write it.")
        members["SKILL.md"] = markdown
    return save({**args, "files": members}, context)


class SkillParams(BaseModel):
    name: str | None = Field(
        default=None,
        description="The skill to load: its name as your skill catalog gives it,"
        " or the name in its frontmatter. The catalog gives a skill by its path when"
        " another skill shares its name; pass that path. A name no skill has returns"
        " the closest matches instead.",
    )
    query: str | None = Field(
        default=None,
        description="Words that describe the task or the skill you need, passed"
        " instead of name. Returns the skills that match best, to load by name;"
        " loads nothing.",
    )
    file_path: str | None = Field(
        default=None,
        description="With name: one of the skill's reference or helper files, by"
        " its path in the skill, such as templates/proposal.docx. Leave it out for"
        " the instructions.",
    )


class UpdateSkillParams(BaseModel):
    action: Literal["write", "delete"] = Field(
        description="Required. write to save or rewrite a skill, delete to remove the user's own."
    )
    id: str | None = Field(
        default=None,
        min_length=1,
        description="An existing skill's id. Required for delete. On write, pass"
        " it only to rewrite that skill; omit it to create one (its id is made from the name).",
    )
    name: str | None = Field(
        default=None,
        min_length=1,
        description="Required on write: the job as the user would say it, in"
        ' words with its own hyphens ("Demo follow-up email"), never an id.',
    )
    description: str | None = Field(
        default=None,
        description="Required on write: one line a reader uses to decide it"
        ' applies ("use this when …").',
    )
    body: str | None = Field(
        default=None,
        min_length=1,
        description="Required on write. The recipe, in markdown.",
    )
    files: dict[str, str] | None = Field(
        default=None,
        description="On write: the skill's other files, each relative name mapped"
        " to its UTF-8 text, such as templates/reply.md. Keep the files a rewritten"
        " skill already has.",
    )
    expected_version: str | None = Field(
        default=None,
        description="The version Skill gave the user's own skill. Required to"
        " rewrite or delete one; leave it out for a first customization.",
    )


class RunSkillHelperParams(BaseModel):
    name: str = Field(description="Required. The loaded skill's name.")
    entrypoint: str = Field(
        description="Required. The helper's path in the skill, such as scripts/fill.py."
    )
    arguments: list[str] | None = Field(
        default=None, description="The helper's command-line arguments."
    )
    stdin: str | None = Field(
        default=None, description="Text to pass the helper on its standard input."
    )


register(
    "Skill",
    schema_from_model(
        "Load one of your skills by name and get its instructions.\n"
        "Returns the SKILL.md body without its frontmatter. Its instructions name the"
        " helper files they use; load one with file_path, and do not guess at other file"
        " names.\n"
        "Call this instead of reading a SKILL.md some other way, then follow the"
        " instructions. Pass query instead of name to search every skill, listed in your"
        " instructions or not: it returns the closest names and loads nothing. Disabled"
        " skills cannot load. Skills do not add tools.",
        SkillParams,
    ),
    view,
    namespace="atlas",
    step=Step(("read", "how Atlas does this"), about=step_words.finding_skills),
)
register(
    "UpdateSkill",
    schema_from_model(
        "Save, rewrite, or delete one of the user's reusable skills, only when they"
        " explicitly ask to save or change a workflow, or to remove one. A skill has no"
        " trigger; a saved task that runs on a schedule is a routine. A lasting change the"
        " user asks for in how a kind of work is done is that request: write the skill's"
        " personal version straight away and confirm in one line once it's saved. That holds"
        " for the built-in briefs too (morning-brief, meeting-brief, meeting-write-up): the"
        " version loads wherever the skill does, in a chat as in the brief's own run. Not"
        " for a change to the work at hand alone, which isn't saved. Any name works: it is"
        " saved lowercase with hyphens ('Daily standup' becomes daily-standup). A personal"
        " skill with the same"
        " name completely replaces the built-in. For a first customization, load the"
        " built-in with Skill, change only what the user asked for, and omit"
        " expected_version; the built-in's other frontmatter, its sources among them, is"
        " kept. Rewriting a personal skill needs its expected_version from Skill. Never"
        " merge contradictory workflows. delete removes only the user's own skill, putting"
        " back the built-in when theirs was a version of one; never a built-in. Returns a"
        " line saying what was saved, for the user in their words.",
        UpdateSkillParams,
    ),
    update,
    namespace="atlas",
    step=Step(("save", "how Atlas does this"), about=step_words.skill_change),
    effects=Effects(scope_checked=True, auto_review=AsItRuns("saves a skill"), acts=True),
)


async def run(args: JsonObject, context: ToolContext) -> str:
    try:
        guard(context)
        await skill_sources.refresh(context)
        skill = catalog.resolve(
            str(args.get("name", "")),
            context.catalog.offered,
            extra_roots=context.catalog.skill_roots,
        )
        entrypoint = str(args.get("entrypoint", ""))
        if not entrypoint.startswith("scripts/"):
            raise ValueError("Choose a helper inside the skill's scripts folder.")
        catalog.safe_file(skill.directory, entrypoint)
        raw_arguments = args.get("arguments")
        arguments: Any = [] if raw_arguments is None else raw_arguments
        if (
            not isinstance(arguments, list)
            or len(cast(list[Any], arguments)) > 100
            or not all(isinstance(a, str) for a in cast(list[Any], arguments))
        ):
            raise ValueError("Provide at most 100 helper arguments as strings.")
        files = catalog.snapshot(skill)
        identity = hashlib.sha256(
            (
                str(context.run_state.task.id if context.run_state.task else "")
                + ":"
                + context.run_state.tool_call_id
                + ":helper"
            ).encode()
        ).hexdigest()
        raw_stdin = args.get("stdin")
        transfers, command = skill_execution.transfer(
            files,
            entrypoint,
            cast(list[str], arguments),
            skill.packages,
            "" if raw_stdin is None else str(raw_stdin),
            identity,
        )
        for path, content in transfers.items():
            guard(context)
            await ask_whole_cloud_computer(
                context,
                lambda computer, asker, path=path, content=content: cloud_computer_files.write_file(
                    computer, path, content, asker
                ),
            )
        result = await ask_whole_cloud_computer(
            context,
            lambda computer, asker: computer.run(
                command,
                120,
                asker,
                identity,
                secrets=saved_secrets(context),
            ),
        )
        guard(context)
        if result.exit_code != 0 or result.timed_out or result.stopped or result.cut:
            raise ValueError("Skill helper did not finish successfully: " + result.output[-2000:])
        data = helper_result(result.output)
        return json.dumps(
            {
                "result": data,
                "output": result.output,
                "message": (
                    "Skill helper executed. Validate generated files before publishing them."
                ),
            }
        )
    except NoAnswer as error:
        return json.dumps({"error": str(error), "uncertain": True})
    except (ValueError, OSError, CloudComputerError, Stopped) as error:
        return tool_error(str(error) or "The user stopped this task.")


register(
    "RunSkillHelper",
    schema_from_model(
        "Run a loaded skill's packaged Python, JavaScript or shell helper "
        "on the task's cloud computer. Dependencies are prepared in that "
        "task, not in the engine. Helper execution does not verify or "
        "publish generated files. Not for your own commands: run those with "
        "Shell. Returns the helper's output and the JSON result it printed, if "
        "any.",
        RunSkillHelperParams,
    ),
    run,
    card=ActionCard(
        APP,
        "Run the skill {name}",
        "Run",
        (
            Line("Skill", "name"),
            Line("Helper", "entrypoint"),
            Line("Arguments", "arguments"),
            Line("Input", "stdin"),
        ),
    ),
    namespace="atlas",
    step=("follow", "a saved way of working"),
    status="commands",
    effects=Effects(
        scope_checked=True,
        review="mixed",
        auto_review=AsItRuns("runs a skill's helper on the cloud computer"),
    ),
    from_others=True,
)


def helper_result(output: str) -> JsonObject | None:
    """A structured helper failure remains a failure even among logs or with a zero exit."""
    result = None
    for candidate in [output, *output.splitlines()]:
        try:
            data: Any = json.loads(candidate)
        except ValueError:
            continue
        if not isinstance(data, dict):
            continue
        fields = cast(JsonObject, data)
        if fields.get("error") or any(
            fields.get(key) is False
            for key in ("success", "ok", "rendered", "recalculated", "created")
        ):
            raise ValueError(
                str(
                    fields.get("error")
                    or fields.get("reason")
                    or "Helper reported incomplete work."
                )
            )
        result = fields
    return result
