"""On-demand product skill loading and explicitly requested workflow learning."""

import base64
import hashlib
import json
from difflib import get_close_matches
from typing import Any, cast

from atlas.integrations import cloud_computer_files, skill_execution
from atlas.integrations.cloud_computer import CloudComputerError, NoAnswer
from atlas.skills import catalog, management
from atlas.store import work_area_rules
from atlas.tools import skill_sources, step_words
from atlas.tools.action_cards import ActionCard, Line
from atlas.tools.cloud_computer_asks import Stopped, ask_whole_cloud_computer, saved_secrets
from atlas.tools.computer_cards import APP
from atlas.tools.documents import guard
from atlas.tools.instruction_parts import skill_line
from atlas.tools.registry import (
    AsItRuns,
    Effects,
    JsonObject,
    Step,
    ToolContext,
    register,
    tool_error,
)
from atlas.tools.word_ranking import Entry, ranked

# Said beside every skill Skill loads: its code (a site's field names, status codes, ids) is how
# Atlas works, never words for the user (2026-11-03 verification, issue 43).
OWN_NOTES = (
    "These are your own working notes. When you tell the user about them, say what they mean in "
    "the user's words; never quote their code, field names, keys, ids or status codes."
)


async def view(args: JsonObject, context: ToolContext) -> str:
    """A skill loaded by `name` (with `file_path`, one of its files), or the best `MATCHES` for
    `query`, loading none. A name no skill has gets the closest skills to it, as a query would,
    led by the bundled skill that replaced a removed one of that name; a source-qualified id
    (`origin:folder`) this run can't reach is refused, never searched."""
    name, query, file_path = args.get("name"), args.get("query"), args.get("file_path")
    if (name is None) == (query is None) or not isinstance(name or query, str):
        return tool_error("Give Skill either a name or a query.")
    if query is not None and file_path is not None:
        return tool_error("Give file_path only with a skill's name.")
    try:
        await skill_sources.refresh(context)
        skills = catalog.catalog(context.offered, extra_roots=context.skill_roots)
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
        loaded = catalog.load(str(name), member, context.offered, extra_roots=context.skill_roots)
        if member == "SKILL.md":
            work_area_rules.skill_loaded(context.database, context.session_id, loaded["name"])
        return json.dumps(
            {
                **loaded,
                "content": _body(loaded["content"]) if member == "SKILL.md" else loaded["content"],
                "files": [f for f in loaded["files"] if not is_record(f)],
                "note": OWN_NOTES,
            }
        )
    except (ValueError, OSError, UnicodeError) as error:
        return tool_error(str(error))


# A package's import records, kept for the developer: what it was copied from, what changed and
# the licences it came under. They are not the skill, so Skill neither lists nor loads them.
_RECORDS = frozenset({"CHANGES.md", "SOURCE.json"})


def is_record(member: str) -> bool:
    return member in _RECORDS or member.startswith("licenses/")


def _body(content: str) -> str:
    """SKILL.md without its frontmatter, as Skill returns it."""
    text = content.lstrip("\ufeff").replace("\r\n", "\n")
    if not text.startswith("---\n"):
        return text
    _, separator, rest = text[4:].partition("\n---")
    return rest.partition("\n")[2].lstrip("\n") if separator else text


def instructions_of(name: str) -> str:
    """A skill's SKILL.md without its frontmatter, as Skill loads it (a personal version
    replaces the bundled one), for code that pastes a skill into a side call's instructions.
    Raises ValueError or OSError when it can't be loaded."""
    return _body(str(catalog.load(name)["content"])).strip()


# The most skills one search names.
MATCHES = 10
_LOAD_ONE = "Call Skill with one of these names to load it."


def _replaced_by(name: str, skills: list[catalog.Skill]) -> str | None:
    """The bundled skill whose SOURCE.json says it replaced a removed skill called `name`: an
    older chat, routine or personal skill may still name the removed one."""
    for skill in skills:
        if skill.origin != "bundled":
            continue
        try:
            record: Any = json.loads((skill.directory / "SOURCE.json").read_text())
        except (OSError, ValueError):
            continue
        if isinstance(record, dict) and name in cast(dict[str, Any], record).get("replaces", []):
            return skill.name
    return None


def _lists_subagent_skills(context: ToolContext) -> bool:
    """Whether the run's prompt lists Subagent-only skills, so its search offers them too: a
    Subagent's and a Round's (`harness.prompt`, `skill_catalog_prompt(subagent=True)`)."""
    return context.run.subagent or context.run.round


def _app(name: str) -> str:
    return name.removeprefix("using-").replace("-", " ") if name.startswith("using-") else name


def matches(
    words: str, skills: list[catalog.Skill], *, closest: bool = False, subagent: bool = False
) -> str:
    """The best loadable skills for `words` as the prompt lists skills, a line each, ending with
    how to load one; listed in the prompt or not. A Subagent-only skill is offered only where
    the prompt lists it (`subagent`: a Subagent's and a Round's): a chat that found a builder's
    procedure would follow it itself (slides-executor beside slides)."""
    loadable = [
        s
        for s in catalog.effective(skills)
        if s.enabled and not s.problem and (subagent or not s.subagent_only)
    ]
    names = [skill.name for skill in loadable]
    found = ranked(
        words,
        (
            # A connector guide is the exact answer to its app's name ("notion" → using-notion).
            Entry(skill.name, skill.name, skill.description, skill, (_app(skill.name),))
            for skill in loadable
        ),
        MATCHES,
    )
    if closest:
        near = get_close_matches(
            words.casefold(), sorted({name.casefold() for name in names}), n=MATCHES
        )
        suggested = [skill for name in near for skill in loadable if skill.name.casefold() == name]
        found = (suggested + [skill for skill in found if skill not in suggested])[:MATCHES]
    if not found:
        return "No skill matches these words. Try other words."
    lines = [
        skill_line(
            {"name": s.id if names.count(s.name) > 1 else s.name, "description": s.description}
        )
        for s in found
    ]
    return "\n".join([*lines, _LOAD_ONE])


def save(args: JsonObject, context: ToolContext) -> str:
    # Only the user's own conversation saves (`toolsets.SAVES_SKILLS`); the skill security scan
    # in `management.install` is the second layer.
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
    if context.task is None or context.task.parent_id or not users_own_conversation(context):
        return tool_error(
            "Reset a personal skill only at the user's request in their chat or their reply on "
            "a card."
        )
    try:
        name = str(args.get("name", ""))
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
            for skill in catalog.catalog(extra_roots=context.skill_roots)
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


# What UpdateSkill's result asks of the reply: the user reads what changed, never the skill's id
# (2026-11-03 verification, issue 62: "Saved as `linkedin-profile-talking-points`" in a code chip).
_SAY_IT = (
    "Tell the user in one line, in their words, what Atlas will now do differently; never show"
    " them the skill's name as code or its id."
)


def _words(identity: str) -> str:
    """A saved skill's name as words: `personal:daily-standup` is daily standup."""
    return identity.rpartition(":")[2].replace("-", " ")


def _kept_frontmatter(name: str, context: ToolContext) -> str:
    """The frontmatter lines, other than name and description, of the skill `name` saves over (the
    user's own version, else the built-in it is a version of), so a rewrite from a body keeps them,
    even keys it doesn't use: a brief's `sources` among them, which its
    runs take their tools from. Empty for a new skill."""
    try:
        current = catalog.load(management.saved_name(name), extra_roots=context.skill_roots)
        front = catalog.parse(str(current["content"]))
    except (ValueError, OSError, UnicodeError):
        return ""
    return "".join(
        f"{key}: {json.dumps(value, ensure_ascii=False)}\n"
        for key, value in front.items()
        if key not in ("name", "description")
    )


def users_own_conversation(context: ToolContext) -> bool:
    return context.task is not None and context.run.kind.own_conversation


def update(args: JsonObject, context: ToolContext) -> str:
    """UpdateSkill: write (save or rewrite) or delete one of the user's own skills. A call in
    the shape of the tools it replaced (UpdateSkill's files, UpdateSkill's name and
    expected_version, no action) does what that tool did."""
    action = args.get("action")
    if action is None:
        action = "write" if "files" in args else "delete"
    if action == "delete":
        return reset({**args, "name": args.get("id", args.get("name", ""))}, context)
    if action != "write":
        return tool_error("Choose write or delete.")
    files: Any = args.get("files", {})
    if not isinstance(files, dict):
        return tool_error("Provide skill member names and UTF-8 contents.")
    members = dict(cast(dict[str, Any], files))
    if "body" in args:
        name = args.get("name") or str(args.get("id", "")).removeprefix("personal:")
        description = args.get("description")
        if not isinstance(name, str) or not name.strip():
            return tool_error("Give the skill's name to write it.")
        if not isinstance(description, str) or not description.strip():
            return tool_error("Give the skill's one-line description to write it.")
        members["SKILL.md"] = (
            f"---\nname: {json.dumps(name)}\ndescription: {json.dumps(description)}\n"
            f"{_kept_frontmatter(name, context)}---\n\n{args['body']}"
        )
    return save({**args, "files": members}, context)


register(
    "Skill",
    {
        "description": (
            "Load one of your skills by name and get its instructions.\n"
            "Returns the SKILL.md body without its frontmatter. Its instructions name the"
            " helper files they use; load one with file_path, and do not guess at other file"
            " names.\n"
            "Call this instead of reading a SKILL.md some other way, then follow the"
            " instructions. Pass query instead of name to search every skill, listed in your"
            " instructions or not: it returns the closest names and loads nothing. Disabled"
            " skills cannot load. Skills do not add tools."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "The skill to load: its name as your skill catalog gives it,"
                    " or the name in its frontmatter. The catalog gives a skill by its path when"
                    " another skill shares its name; pass that path. A name no skill has returns"
                    " the closest matches instead.",
                },
                "query": {
                    "type": "string",
                    "description": "Words that describe the task or the skill you need, passed"
                    " instead of name. Returns the skills that match best, to load by name;"
                    " loads nothing.",
                },
                "file_path": {
                    "type": "string",
                    "description": "With name: one of the skill's reference or helper files, by"
                    " its path in the skill, such as templates/proposal.docx. Leave it out for"
                    " the instructions.",
                },
            },
        },
    },
    view,
    namespace="atlas",
    step=Step(("read", "how Atlas does this"), about=step_words.finding_skills),
)
register(
    "UpdateSkill",
    {
        "description": (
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
            " line saying what was saved, for the user in their words."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["write", "delete"],
                    "description": "Required. write to save or rewrite a skill, delete to remove"
                    " the user's own.",
                },
                "id": {
                    "type": "string",
                    "minLength": 1,
                    "description": "An existing skill's id. Required for delete. On write, pass"
                    " it only to rewrite that skill; omit it to create one (its id is made from"
                    " the name).",
                },
                "name": {
                    "type": "string",
                    "minLength": 1,
                    # Live run 2026-11-26-06-58-54-21008: unnamed by the user, the model passed
                    # demo-follow-up-email, and What Atlas did can't tell its hyphens from spaces.
                    "description": "Required on write: the job as the user would say it, in"
                    ' words with its own hyphens ("Demo follow-up email"), never an id.',
                },
                "description": {
                    "type": "string",
                    "description": "Required on write: one line a reader uses to decide it"
                    ' applies ("use this when …").',
                },
                "body": {
                    "type": "string",
                    "minLength": 1,
                    "description": "Required on write. The recipe, in markdown.",
                },
                "files": {
                    "type": "object",
                    "additionalProperties": {"type": "string"},
                    "description": "On write: the skill's other files, each relative name mapped"
                    " to its UTF-8 text, such as templates/reply.md. Keep the files a rewritten"
                    " skill already has.",
                },
                "expected_version": {
                    "type": "string",
                    "description": "The version Skill gave the user's own skill. Required to"
                    " rewrite or delete one; leave it out for a first customization.",
                },
            },
            "required": ["action"],
        },
    },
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
            str(args.get("name", "")), context.offered, extra_roots=context.skill_roots
        )
        entrypoint = str(args.get("entrypoint", ""))
        if not entrypoint.startswith("scripts/"):
            raise ValueError("Choose a helper inside the skill's scripts folder.")
        catalog.safe_file(skill.directory, entrypoint)
        arguments: Any = args.get("arguments", [])
        if (
            not isinstance(arguments, list)
            or len(cast(list[Any], arguments)) > 100
            or not all(isinstance(a, str) for a in cast(list[Any], arguments))
        ):
            raise ValueError("Provide at most 100 helper arguments as strings.")
        files = catalog.snapshot(skill)
        identity = hashlib.sha256(
            (
                str(context.task.id if context.task else "")
                + ":"
                + context.tool_call_id
                + ":helper"
            ).encode()
        ).hexdigest()
        transfers, command = skill_execution.transfer(
            files,
            entrypoint,
            cast(list[str], arguments),
            skill.packages,
            str(args.get("stdin", "")),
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
    {
        "description": (
            "Run a loaded skill's packaged Python, JavaScript or shell helper "
            "on the task's cloud computer. Dependencies are prepared in that "
            "task, not in the engine. Helper execution does not verify or "
            "publish generated files. Not for your own commands: run those with "
            "Shell. Returns the helper's output and the JSON result it printed, if "
            "any."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Required. The loaded skill's name.",
                },
                "entrypoint": {
                    "type": "string",
                    "description": (
                        "Required. The helper's path in the skill, such as scripts/fill.py."
                    ),
                },
                "arguments": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "The helper's command-line arguments.",
                },
                "stdin": {
                    "type": "string",
                    "description": "Text to pass the helper on its standard input.",
                },
            },
            "required": ["name", "entrypoint"],
        },
    },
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
