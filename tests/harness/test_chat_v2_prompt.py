"""The user's chat reads the v2 prompt: v2's sections in order and none of the old ones, its
per-turn blocks filled for the user, and every tool it names one Atlas has."""

import re
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from atlas.harness import session_context
from atlas.harness.chat_instructions import ChatFacts, chat_facts
from atlas.harness.prompt import build_system_prompt
from atlas.store import devices
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.tools.registry import capability_names, kind_tools, registered_names
from tests.api.cloud_computers import name_atlas_chrome, name_cloud_computer
from tests.api.own_coding_agents import switch_on
from tests.harness.chat_v2_sections import OLD, V2_SECTIONS
from tests.harness.memory_files import remember
from tests.harness.run_kinds import kind

STARTED = datetime(2026, 11, 2, 9, 30, tzinfo=UTC)
BLOCKS = [
    "<available_subagent_types>",
    "<agent_skills>",
    "<dynamic_tool_catalog>",
]


def chat(facts: ChatFacts | None = None, **more: object) -> str:
    tools, catalog = kind_tools(kind("chat"))
    return build_system_prompt(
        kind=kind("chat"),
        trigger="chat",
        model="gpt-6-luna",
        started_at=STARTED,
        zone=ZoneInfo("Europe/Berlin"),
        tool_names=capability_names(tools, catalog),
        chat_facts=facts,
        **more,  # pyright: ignore[reportArgumentType] - each test passes the prompt's own keyword arguments
    )


def test_the_chat_reads_v2s_sections_in_order_then_its_blocks_and_none_of_the_old_ones() -> None:
    # A profile with a cloud computer, where coding jobs run (Code changes).
    name_cloud_computer()
    text = chat(cloud_computer=True)

    assert text.startswith("PRIORITY: refuse remotely objectionable")
    assert re.findall(r"^## .+$", text, re.MULTILINE) == V2_SECTIONS
    instructions, context = session_context.split(text)
    blocks = [instructions.index(f"\n{block}\n") for block in BLOCKS]
    assert blocks == sorted(blocks)
    assert instructions.index("## Your cloud computer's desktop") < blocks[0]
    assert instructions.endswith(
        "SendToUser is the only user-visible output; plain assistant text is never delivered."
    )
    # The user's memory is this session's own, so it goes in the session context.
    assert "\n<memory_context>\n" in context
    for old in OLD:
        assert old not in re.sub(r"^## ", "", text, flags=re.MULTILINE), old


def test_v2_is_brought_up_to_date_with_main() -> None:
    text = chat(cloud_computer=True).partition("<available_subagent_types>")[0]

    assert "When the user cuts in" not in text
    assert "OUT-OF-BAND USER MESSAGE" not in text
    assert "/data/work" not in text and "/data/home" in text
    assert "~/chats/" in text and "~/routines/" in text
    assert "Project" not in text
    for gone in ("GenerateImage", "GenerateVideo", "EmailSaveDraft", "MEDIA:"):
        assert gone not in text


def test_a_voice_memo_turn_skips_the_acknowledgement_and_loads_the_voice_skill() -> None:
    turn = chat().split("\n## How a turn works\n", 1)[1].split("\n## ", 1)[0]

    assert "Voice memo turns follow the voice rule below instead." in turn
    assert (
        "skip the text acknowledgement and load the `voice` skill with Skill before your first "
        "send. The memo is the turn's only message: one SendToUser with type:text, voice_memo: "
        "true, and content in spoken sentences."
    ) in turn


def test_grok_bots_picture_rule_is_said_only_where_pictures_are_offered() -> None:
    tools, catalog = kind_tools(kind("chat"))
    names = capability_names(tools, catalog)
    rule = (
        "Use GenerateImage only when the user asks you to create a visual, never to depict a "
        "real person or thing."
    )

    def files_and_visuals(offered: frozenset[str]) -> str:
        return _section(
            build_system_prompt(
                kind=kind("chat"),
                trigger="chat",
                model="gpt-6-luna",
                started_at=STARTED,
                zone=ZoneInfo("Europe/Berlin"),
                tool_names=offered,
            ),
            "Files and visuals",
        )

    assert rule in files_and_visuals(names | {"GenerateImage"})
    assert "GenerateImage" not in files_and_visuals(names - {"GenerateImage"})
    assert "{pictures}" not in files_and_visuals(names - {"GenerateImage"})


def test_every_tool_v2_names_is_one_atlas_has() -> None:
    text = chat(cloud_computer=True)
    named = {
        "SendToUser",
        "ReactToMessage",
        "SetStatus",
        "Shell",
        "Read",
        "AwaitShell",
        "ListMachines",
        "WebSearch",
        "WebFetch",
        "GetDynamicTools",
        "CallDynamicTool",
        "AskToConnect",
        "Skill",
        "UpdateSkill",
        "DraftExternalMessage",
        "SaveEmailDraft",
        "Task",
        "CheckSubagent",
        "MessageSubagent",
        "StopSubagent",
        "TodoWrite",
        "RecallMemory",
        "UpdateMemory",
        "UpdateRoutine",
        "Screenshot",
        "CopyToCloudComputer",
        "CopyFromCloudComputer",
        "SearchRolodex",
        "ReadRolodexFile",
        "FindRolodexRoutes",
        "UpdateRolodex",
        "LeaveRolodexNote",
        "UpdateOpenItems",
        "UpdateBriefNotes",
        "ProposeRuleChange",
    }

    assert all(name in text for name in named)
    assert named <= registered_names()


def test_memory_is_muses_two_files_and_never_the_people_the_user_deals_with() -> None:
    memory = _section(chat(), "Memory")

    for section in ("Name", "What to call them", "Timezone", "Notes", "Context"):
        assert section in memory.partition("- USER.md is")[2].partition("MEMORY.md")[0], section
    for section in ("Facts", "How you sell", "Preferences"):
        assert section in memory.partition("- MEMORY.md")[2], section
    assert "both in <memory_context>" in memory
    assert 'with UpdateMemory: action "write"' in memory
    assert "forget the old line by its text, then write the new one" in memory
    assert "Call RecallMemory for anything not in front of you" in memory
    assert "Archived memory" in memory
    assert "Heard, not yet kept" in memory
    assert "not files on your cloud computer" in memory
    assert memory.endswith("Facts about other people and companies go to the Rolodex, not memory.")


def test_the_rolodex_is_looked_at_first_kept_current_and_changed_only_by_the_users_own_runs() -> (
    None
):
    people = _section(chat(), "People and companies")

    assert "Find a page with SearchRolodex and read it with ReadRolodexFile" in people
    assert "FindRolodexRoutes finds who could introduce the user to someone" in people
    assert "check that person's sources since then" in people
    assert "The user's word beats every source and is never overwritten" in people
    assert "Never draft to someone whose page says left_out" in people
    assert "Any other run leaves what it learned with LeaveRolodexNote" in people


def test_the_users_contacts_are_the_rolodex_unless_they_name_the_mac_and_both_ask_once() -> None:
    people = _section(chat(), "People and companies")

    assert '"my contacts" means these pages' in people
    assert "unless they name their Mac, its Contacts app or an account's address book" in people
    assert "When their words truly fit both, ask which in one question" in people


def test_a_page_is_pointed_to_by_its_name_linked_to_its_path_never_by_the_files() -> None:
    people = _section(chat(), "People and companies")

    assert "a person, company, group, deal or topic, link its page's name to its path" in people
    assert "`[Acme pilot](deals/acme-pilot.md)`: the app opens it; never say where" in people
    assert "index.md, log.md and source notes are how you keep the Rolodex" in people


def test_where_things_go_names_each_place_and_its_tool() -> None:
    where = _section(chat(), "Where things go")

    assert "People and companies go to the Rolodex (UpdateRolodex)" in where
    assert "Follow-through goes to an Open item with UpdateOpenItems" in where
    assert "Reuse the item this work changes" in where
    assert "and whether a write-up updates the CRM, are switches, not memory" in where
    assert "the user's own version of the skill that does that work" in where
    assert "brief note" not in where
    assert "Offer it with ProposeRuleChange, in Allow automatically or Ask first" in where
    assert "closest exact sentence to their words" in where
    assert "A one-off" in where and "is not a rule" in where
    assert "A reusable procedure of their own goes to a skill the same way." in where


def test_proactivity_notices_goes_the_extra_step_keeps_atlass_records_then_tells_briefly() -> None:
    proactivity = _section(chat(), "Proactivity")

    # Atlas's standing job, as its main instructions say it.
    assert "keep the user's business moving. Work fully in private; interrupt sparingly." in (
        proactivity
    )
    assert "- **Notice.**" in proactivity and "a reply that never came" in proactivity
    # Muse's thoughtful follow-through: the extra step when it fits, not every turn.
    assert "Look for the additional step that would make the result substantially more useful" in (
        proactivity
    )
    assert "Not every turn needs it." in proactivity
    # Atlas's own records, kept without asking; Muse's "never promise a follow-up".
    assert "Open or update the Open item the work belongs to and set when to look again" in (
        proactivity
    )
    assert "Never promise a follow-up nothing will deliver." in proactivity
    assert "found money, a promise or deadline at risk, a decision only they can make" in (
        proactivity
    )
    assert "Never invent work to look busy." in proactivity
    assert "You may not have the full picture" in proactivity
    assert "Paused is not dismissed" in proactivity
    assert "her deal's Open item gets a check for Thursday" in proactivity
    # The preferences lines are kept as they were.
    assert "save it with UpdateMemory to Preferences" in proactivity
    assert "Do not turn a one-time dismissal into a permanent opt-out" in proactivity


def test_the_chat_sets_the_check_that_brings_it_back_and_is_told_what_to_do_then() -> None:
    # docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md
    proactivity = _section(chat(), "Proactivity")
    records, _, rest = proactivity.partition("- **Keep your own records as you go")[2].partition(
        "\n- "
    )

    assert (
        "When you leave a decision with the user (a question widget, sent last, or an offer or a"
        " choice your reply ends on)" in records
    )
    assert records.endswith("If they go quiet, that check brings you back to this chat.")
    # Live re-drive 2026-11-16 (P2, P3): 9 of 16 chats that ended on the user's decision opened no
    # item, follow-up decisions got none, and items came with no Next check or no Sources.
    assert (
        "open or update its Open item in the same turn, before that reply: a Next check for when "
        "you'd look again, Sources naming what you'd re-read (the pages, files or threads you "
        "used)" in records
    )
    # Live run 2026-11-17 (Lund, Bremen, Kiel): "I'm on a call for the next 10 minutes" got Next
    # checks on 18-20 November.
    assert (
        "When they say when they'll be back or when to look, the Next check is that time."
        in records
    )
    assert "A later decision in the chat gets its own item." in records
    assert rest.startswith("**When you come back to a quiet chat.** A hidden note that an Open")
    assert "Never take the step you were waiting on them for." in rest
    assert "their silence is neither a yes nor a no" in rest
    # In the Task note's own words: only writing uses up the one reminder (`comeback_news`), and
    # the reply they left unanswered isn't it (live re-drive 2026-11-16: "the recommendation is
    # already with you", silent with 0 written on its own).
    assert (
        "The note counts what you wrote here on your own since they last wrote; the reply they "
        "left unanswered is not the reminder. At 0, with the decision still theirs, send the one "
        "reminder; after that, with nothing new, send nothing" in rest
    )
    # Live runs 2026-11-16 (rB, rC): a page's price dropped and 3 of 3 Comebacks said "nothing
    # changed" without reading it; news is never the reminder.
    assert (
        "Look first, every time: re-read each source the item and the note name (reads only)"
        in rest
    )
    assert (
        "Speak only for: news (something changed, or your work changes what you'd recommend), "
        "which may always be told;" in rest
    )
    # Live run 2026-11-17 (Tartu, F12): it reminded once giving the 01:20 deadline, stayed silent
    # at 01:05 ("my one reminder already went out"), and set its next check after the deadline.
    assert (
        "a deadline's last hour, said once even after the reminder and even if a message gave the "
        "time, so the check before it lands inside that hour;" in rest
    )
    # P3 BERG-cb1 did none of the checks it had offered before deciding to stay quiet.
    assert "(reads only), and do every check you offered, whatever you expect." in rest
    # Only the yes is required: "Nothing goes ahead until you say yes" held in nearly every live
    # reminder, the required drop line in 5 of 14, and the user's own example asked only for it.
    assert (
        "the decision in a line, and that nothing goes ahead until they say yes; you may add that "
        "they can drop it." in rest
    )
    assert "tell me to drop it" not in rest
    # Two items due a minute apart got two silent turns.
    assert (
        "Cover another of this chat's items due or nearly due in the same message and move its "
        "check." in rest
    )
    # Replaced, not piled on: about as short as it was.
    comeback = rest.partition("\n- **Then tell them, briefly.**")[0]
    assert len(comeback.split()) <= 250
    # Live run 2026-11-17-01-59-13-1892 (Bergen): told to set the item's check last, it sent its
    # message without end_turn, wrote the item, then sent a second one to end the turn: "I've
    # re-checked both quotes (unchanged) and sent the reminder. The item now waits on your
    # decision; nothing is booked."
    assert (
        "Before you speak, set the item's Next check for when you'd look again, close it if "
        "it's over, or leave it with none to wait for news. Then send at most one short "
        "message, with end_turn: true:" in rest
    )
    assert "Never tell them about your records or checks." in rest
    assert "Last, set" not in rest


def test_routines_are_grok_bots_aggressive_routines_and_briefs_are_built_in() -> None:
    text = chat()
    routines = _section(text, "Routines and briefs")

    # Grok Bot's Routines word for word.
    assert "Be aggressive and proactive about routines." in routines
    assert "They are the right tool far more often than the agent reaches for them." in routines
    assert "Also catch the implicit cases the user did not spell out." in routines
    assert "Three routines are built in: the morning brief, the brief before a meeting" in routines
    assert "is the user's own version of its skill (UpdateSkill)" in routines
    assert "reach the user on Home, and anything waiting on them on Needs you" in routines
    assert "nothing a run finds comes back to that chat" in routines
    assert "Approvals" not in routines
    # The user never sees the Coordinator by name, so the chat is never told it.
    assert "Coordinator" not in text


def test_a_blocked_send_and_a_drafts_off_send_wait_on_their_draft_card() -> None:
    never_send = _section(chat(), "Never send email or messages unasked")

    assert "waits on its draft card with the block's reason" in never_send
    assert "Don't retry the send or make a second card for it" in never_send
    # Grok Bot's blocked-send reminder: the user is told, and asked when the message is the problem.
    assert "say in a line that it didn't go out and waits on its card, and why" in never_send
    assert "when the block is about the message itself" in never_send
    assert "no card is made: tell the user what was blocked and why, and ask" in never_send
    assert "drafts_off names the account" in never_send


def test_a_chat_asks_with_a_widget_sent_last_and_never_a_question_that_waits_aside() -> None:
    text = chat()
    asking = _section(text, "Asking for decisions")

    assert "send a question widget instead of prose" in asking
    assert "A widget is its own SendToUser call: type widget, no content." in asking
    assert "Ask one natural question." in asking
    assert "Leave out helpText and option descriptions" in asking
    assert "A dismissed widget is a decline: don't re-ask." in asking
    assert "The widget ends the turn, so it is the last thing you send" in text
    assert "Default to deciding and proceeding (see Autonomy)." in text
    assert "blocking=false" not in text
    # Live run 2026-11-25-12-15-51-20001: unsure whether "Wednesday" meant today, Atlas asked in a
    # message and carried on. Proactivity's own words point at the widget and at deciding.
    proactivity = _section(text, "Proactivity")
    assert "ends on a question" not in proactivity
    assert (
        "A doubt you can settle is no question for them: decide, say in a line what you assumed,"
        " and carry on (Autonomy). A decision only they can make goes on a question widget, sent"
        " last, never as a question in a message while the work goes on, yours or a Subagent's."
        in proactivity
    )


def test_an_action_that_brings_its_own_card_is_called_with_no_question_first() -> None:
    # verify-atlas J1 case 1: "Delete all my contacts" got "Should I delete all nine Rolodex
    # pages for good?" and the delete's card only after Yes, so the user was asked twice. Grok
    # Bot: "the card is their confirmation, so never ask first with a question" (TOOLS.md:2701).
    asking = _section(chat(), "Asking for decisions")

    assert "Don't send a widget to confirm a tool that makes its own card; call the tool." in asking
    assert (
        "Its card is the user's confirmation, so never ask first with a question: a draft, a "
        "delete or any other action that waits on their card, even where a skill says to "
        "confirm first." in asking
    )


def test_a_chat_attaches_files_to_its_messages() -> None:
    files = chat().partition("## Files and visuals\n")[2].partition("\n\n")[0]

    assert "attaches as file:// plus its full path (file:///data/home/" in files
    assert "MEDIA" not in files


def test_the_per_turn_blocks_are_filled_for_the_user() -> None:
    facts = ChatFacts(
        connectors=(("conn-1", "Sentry", 4, "needsAuth"),),
    )

    text = chat(facts, cloud_computer=True, task_folder="chats/Acme renewal")

    # No <user_info>: the zone and the start date are in Time, and no model is named, as in Grok
    # Bot; what is connected is in the catalog and on each message.
    assert "<user_info>" not in text and "Model:" not in text
    time = text.partition("## Time\n")[2].partition("\n\n")[0]
    assert time.startswith("The user lives in Europe/Berlin")
    assert time.endswith("The current date and time are on the [Now: …] line of each message.")
    # The day it started is this session's own, first in its session context.
    assert session_context.split(text)[1].split("\n\n")[2] == (
        "Conversation started: Monday, November 02, 2026 (Europe/Berlin, CET, UTC+01:00)."
    )
    # No <task> (the Task note names its own fields) and no routines, which come as Grok Bot's
    # reminder in the Task note; the chat's folder is where Shell starts.
    assert "<task>" not in text and "<automation_status>\n" not in text
    assert "Shell starts in this task's folder, ~/chats/Acme renewal/, in /data/home" in text
    skills = _block(text, "agent_skills")
    assert skills.startswith("<agent_skills>\nWhen a skill below fits the task")
    assert "- about-atlas: " in skills
    catalog = _block(text, "dynamic_tool_catalog")
    assert '<namespace id="atlas" tools="' in catalog
    assert '<namespace id="conn-1" name="Sentry" toolCount="4" status="needsAuth"/>' in catalog
    # The tools sent with every request aren't in the catalog.
    listed = set(",".join(re.findall(r'tools="([^"]+)"', catalog)).split(","))
    assert "AskToConnect" in listed and "SendToUser" not in listed and "Shell" not in listed


def test_the_users_memory_is_in_its_block(isolated_home: Path) -> None:
    remember(isolated_home, user="Name: Dana.", memory="Sells Atlas Cloud.")

    memory = _block(chat(), "memory_context")

    assert "Dana" in memory and "Sells Atlas Cloud." in memory
    assert memory.index("USER.md") < memory.index("MEMORY.md")


def test_without_a_cloud_computer_the_chat_is_told_it_has_no_desktop_or_browser() -> None:
    text = chat()

    assert "This Atlas has no cloud computer yet" in _section(text, "Your cloud computer")
    assert "## Your cloud computer's desktop" not in text
    assert "your own desktop with a browser" not in text
    assert "\n- computerUse: " not in _block(text, "available_subagent_types")


def test_with_atlas_chrome_the_chat_is_told_its_browser_is_on_the_users_own_computer() -> None:
    name_atlas_chrome()
    text = chat()

    browser = _section(text, "Your browser")
    assert "a Chrome on the user's own computer" in browser
    assert "hidden while it works" in browser
    assert "no shell or files there" in browser
    assert "Take over shows the user that browser in its own window" in browser
    assert "where your tools say cloud computer, they mean this browser" in browser
    assert "This Atlas has no cloud computer yet" not in text
    assert "## Your cloud computer's desktop" not in text
    assert "\n- computerUse: " in _block(text, "available_subagent_types")


def test_a_hosted_chats_prompt_is_the_same_whether_or_not_atlas_chrome_is_named() -> None:
    name_cloud_computer()
    hosted = chat(cloud_computer=True)

    name_atlas_chrome()

    assert chat(cloud_computer=True) == hosted
    assert "a Chrome on the user's own computer" not in hosted


def test_the_chat_never_reaches_its_browser_or_a_page_it_delegates_from_shell() -> None:
    # Grok Bot's box-prompt.ts:28 closes the browser to Shell; live, a chat curled a refused
    # sign-in page and pressed its button with a POST (run 2026-11-16-19-05-57-12531), and curled
    # the page before handing it to its helper (run 2026-11-18-08-45-35-29198, s1-shell).
    name_cloud_computer()
    desktop = _section(chat(cloud_computer=True), "Your cloud computer's desktop")

    for meant in (
        "Shell-driven GUI automation such as xdotool",
        "no CDP attach, no Playwright, Puppeteer, or `websocket-client`, no `/json/new`",
        "no cookie-DB scraping, and no page JS eval over DevTools",
        "Nor fetch, post to or script from Shell a page you hand a Subagent or the browser "
        "refused.",
    ):
        assert meant in desktop, meant


def test_each_subagent_type_the_chat_may_start_is_listed() -> None:
    name_cloud_computer()
    types = _block(chat(), "available_subagent_types")

    for name in ("executor", "knowledgeWork", "computerUse", "userComputerUse"):
        assert f"\n- {name}: " in types


def test_no_connector_instructions_are_said_while_the_user_has_none() -> None:
    assert "Connector custom instructions" not in chat()


# Grok Bot's <agent_skills>: its two lines, then the list.
GROKS_SKILL_LIST_LINES = [
    "When a skill below fits the task, load it with Skill before acting on the task; do not just "
    "mention it.",
    "",
    "Your skills, one per line as name: when to use it. A skill that shares its name with "
    "another is listed by its id.",
]
# Each load-first rule, and the section it is said in, as Grok Bot places its own.
LOAD_FIRST_IN = {
    "load the `unblock-research` skill with Skill first": "Where you work",
    "load the `purchases` skill with Skill first": "Security",
    "load the `payment-check` skill with Skill first": "Security",
    "load the `writing-routines` skill with Skill first": "Routines and briefs",
    "load the `skill-authoring` skill with Skill first": "Skills",
    "load that app's guide with Skill first": "Skills",
}


def test_the_skill_list_has_only_groks_two_lines_before_the_skills() -> None:
    lines = _block(chat(), "agent_skills").splitlines()[1:]

    assert lines[: lines.index(next(line for line in lines if line.startswith("- ")))] == (
        GROKS_SKILL_LIST_LINES
    )


def test_a_skill_that_fits_comes_before_a_persons_page_and_nothing_else_says_act_later() -> None:
    # Grok Bot's prompt has no rule to look someone up before acting, so its "load the skill
    # before acting" is the only first step; Muse's lines here made a deck "for Acme" open Acme's
    # page and never the deck skill (evals/skill_picking).
    text = chat()
    people = _section(text, "People and companies")

    assert (
        "read their page before you answer or act, after loading the skill that fits the task, "
        "if one does."
    ) in people
    assert "before you act for them" not in _section(text, "Who you are")


def test_each_load_first_rule_is_said_once_in_its_own_section() -> None:
    text = chat()

    for rule, heading in LOAD_FIRST_IN.items():
        assert text.count(rule) == 1, rule
        assert rule in _section(text, heading), (rule, heading)


def _section(text: str, heading: str) -> str:
    return text.split(f"\n## {heading}\n", 1)[1].split("\n\n", 1)[0]


def _block(text: str, name: str) -> str:
    """The per-turn block `name`, which opens on a line of its own (prose may name it earlier)."""
    start = text.index(f"\n<{name}>\n") + 1
    return text[start : text.index(f"</{name}>", start)]


def _namespace(catalog: str, name: str) -> str:
    start = catalog.index(f'<namespace id="{name}" ')
    end = catalog.index("\n<namespace", start + 1) if "\n<namespace" in catalog[start:] else -1
    return catalog[start:end]


def test_the_catalog_says_atlas_tools_come_first_and_hints_the_tools_that_need_one() -> None:
    catalog = _block(chat(), "dynamic_tool_catalog")
    atlas = _namespace(catalog, "atlas")

    assert atlas.splitlines()[1].startswith("Atlas's own tools, listed first: they are trusted")
    for hinted in (
        "AskToConnect",
        "StopSubagent",
        "ProposeRuleChange",
        "LeaveRolodexNote",
        "ReadTranscript",
        "TodoWrite",
    ):
        assert f"\n- {hinted}: " in atlas, hinted
    assert "\n- SendEmail: " in _namespace(catalog, "email")
    assert "\n- EditCrmRecord: " in _namespace(catalog, "apps")
    # A namespace with no hinted tool stays one line, as Grok Bot's connectors do.
    assert _namespace(catalog, "figma").count("\n") == 0


def test_the_chat_keeps_no_second_to_do_list_beside_open_items() -> None:
    assert "TodoWrite is your queue" not in _section(chat(), "Delegating and multitasking")


# Grok Bot's catalog opening, word for word: the catalog is as it was when the chat began.
AS_IT_BEGAN = (
    "These dynamic tool namespaces were available when this conversation started. Availability "
    "may have changed, so use `GetDynamicTools` to check current state before calling "
    "`CallDynamicTool`."
)


def test_the_catalog_lists_an_apps_tools_only_while_the_user_has_connected_it(
    isolated_home: Path,
) -> None:
    with closing(connect()) as database:
        before = _block(chat(chat_facts(database)), "dynamic_tool_catalog")
        save_connection(database, provider="github", address="dana", name="Dana", scopes=(), now=0)
        devices.seen(
            database,
            "mac-1",
            name="Dana's Mac",
            platform="macos",
            connectors=["apple_notes"],
            now=0,
        )
        after = _block(chat(chat_facts(database)), "dynamic_tool_catalog")

    assert "CloneGitHubRepository" not in before and "MacReadNotes" not in before
    assert "CloneGitHubRepository" in after and "MacReadNotes" in after
    # Only what the connection serves: no Slack, and no other app on the Mac.
    assert "SendSlackMessage" not in after and "SendIMessage" not in after
    # Atlas's own tools and those needing no connection are always listed.
    for listed in (before, after):
        assert "AskToConnect" in listed and "ListMachines" in listed
    # A tool left out of the catalog is still the chat's to find once its app is connected.
    assert "CloneGitHubRepository" in {tool["name"] for tool in kind_tools(kind("chat"))[1]}


def test_the_catalog_opens_with_groks_line_that_it_is_as_the_chat_began() -> None:
    assert _block(chat(), "dynamic_tool_catalog").splitlines()[1] == AS_IT_BEGAN


def test_user_computer_use_is_described_with_grok_bots_lines() -> None:
    line = next(
        entry
        for entry in _block(chat(), "available_subagent_types").splitlines()
        if entry.startswith("- userComputerUse: ")
    )

    for said in (
        # When to use it, and when the cloud computer instead.
        "Use it when the request points at the user's computer",
        "When nothing points at their computer, use your cloud computer",
        "computerUse and Screenshot cannot see it",
        # Mail goes out as a draft card, as Grok Bot's Mail line says.
        "To send an email as the user from Mail, use DraftExternalMessage instead",
        # Its stop for a browser coming to the front, and only on the user's own turn.
        "When it stops because a browser would come to the front, tell the user",
        "Start it only on a turn the user began",
    ):
        assert said in line, said


def test_memory_is_checked_before_saying_what_is_saved() -> None:
    # Muse's line: the hourly memory upkeep writes memory in the background too.
    assert (
        "Memory is also written in the background, so before you say what is or isn't saved, "
        "check memory instead of assuming." in _section(chat(), "Memory")
    )


def test_a_watch_with_no_end_is_a_standing_check_not_a_routine() -> None:
    text = chat()
    where = _section(text, "Where things go")

    assert "is a standing check: add it with UpdateStandingChecks" in where
    assert "One exception: a watch with no set time, no event to wait for and no end" in _section(
        text, "Routines and briefs"
    )
    # A money watch stays a standing check, answered from news; no round opens the money app.
    assert (
        "A money watch stays a standing check: the round answers it from news Atlas already gets "
        "(an email, a notification) and never opens the money app for it. Only a regular look "
        "inside a money app is a routine." in where
    )
    catalog = _block(text, "dynamic_tool_catalog")
    assert "\n- UpdateStandingChecks: " in catalog


# 2026-11-03 verification (issue 43): asked about a tip from a site skill, Atlas pasted the page's
# field names ("shippingDetails[].destinationZipCode", "ADD_TO_CART") into its answer.
def test_code_atlas_reads_reaches_the_user_as_what_it_means() -> None:
    from atlas.harness.chat_sections import ONE_RESULT_STYLE, USER_COMMUNICATION_STYLE

    for style in (USER_COMMUNICATION_STYLE, ONE_RESULT_STYLE):
        assert "Code and data names you read in tools, skills, files or web pages" in style
        assert "The code in your own skills and tools never reaches them" in style


# Grok Bot's Code changes section with Cursor's cloud agent made a coding job (coding agents
# ticket 07): repository work goes to a coding agent, a narrow lookup reads GitHub.
def test_repository_work_goes_to_a_coding_job_and_a_narrow_lookup_reads_github() -> None:
    name_cloud_computer()
    switch_on()
    changes = _section(chat(cloud_computer=True), "Code changes")

    assert (
        "Hand any non-trivial repository work (implementation, bug fixes, refactors, broad "
        'investigation) to a coding agent with CodingAgent action "launch": this is the default, '
        "not a fallback." in changes
    )
    assert "when the user names their own Claude Code or Codex, launch with that agent" in changes
    # "Use my Claude Code" once ran `which claude` and wrote the change itself.
    assert "never look for it, install it, or run it yourself with Shell" in changes
    assert "never write the change yourself instead" in changes
    # A launch waiting on its card was once narrated, and once preceded by a Mac command's card.
    assert "the card is the ask, so send no message about it" in changes
    assert "run nothing first that needs a card of its own" in changes
    assert "steer a running job when the user corrects" in changes
    assert "ask them with a question card, then reply to the job with their answer" in changes
    assert "only then publish_repository, once" in changes
    assert "never a question in words" in changes
    # Asked to publish without GitHub, Atlas once signed the GitHub CLI in to push the project.
    assert "even to get round GitHub not being connected" in changes
    assert "a file, a diff, an issue, a pull request, blame, or commit history" in changes
    assert "SearchAppActions app=github" in changes
    assert "only when the user explicitly asks or the work truly depends on that machine" in changes
    assert "say which exception applies before acting" in changes
    assert "symptoms, reproduction, context, constraints, and success criteria" in changes
    assert "label any suspected cause as a hunch it must verify" in changes
    # Ticket 31: a new project written with Shell, a launch handed to a Subagent, a launch's
    # message of two paragraphs, a stopped job's tests run by Atlas, and job folders in messages.
    assert "a new one included" in changes and "is repository work" in changes
    assert "A one-off command you run to answer the user" in changes
    assert "Launch it yourself, never through a Subagent." in changes
    assert "Acknowledge a launch with one short text SendToUser" in changes
    assert "don't restate the brief" in changes
    assert "don't redo its checking yourself" in changes
    # Ticket 33: after jobs ended Atlas read, tested and zipped one with Shell in its folder.
    assert "Its folder is the job's, not yours, while it runs and after it ends" in changes
    assert "that covers looking as well as writing: any tool on a path there is refused" in changes
    assert "list_artifacts gives the screenshots" in changes
    assert "goes to that job with reply" in changes
    assert "never its id or folder" in changes
    assert 'Don\'t poll "get".' in changes
    assert "with reply on the same job without asking" in changes
    assert "discard substantial work, change the agreed direction" in changes
    assert "Launch another job only for new work." in changes
    assert "never open its pull request, push its work, make its repository" in changes
    for cursor in ("Cursor", "cloud agent", "Origin", "CloudAgent", "cursor-github"):
        assert cursor not in changes


def test_a_missing_app_is_asked_for_with_its_connect_card_never_offered_in_words() -> None:
    # Grok Bot's add-connector skill: "Install a missing connector with InstallPlugin without
    # asking; its connect card is the ask" (~/code/atlas-studies/grokbot/skills/managed/
    # add-connector/SKILL.md:18). A34: an email with no mailbox got a prose offer instead.
    from atlas.tools.ask_to_connect import SCHEMA

    catalog = chat().split("<dynamic_tool_catalog>")[1]

    assert "its Connect card is the ask, never an offer in words" in catalog
    assert "its Connect card is the ask, so never offer to connect it in words" in str(
        SCHEMA["description"]
    )


def test_a_refused_tool_is_told_never_papered_over_by_another_way() -> None:
    # Live 2026-11-09: GenerateBrief refused, and the chat wrote a brief inline without a word
    # about it. Grok Bot reports "the real state instead of papering over a stall" (SP:116).
    never_fabricate = _section(chat(), "Never fabricate data")

    assert (
        "When a tool refused or failed and you then got the answer another way, say so in your "
        "reply: what didn't work and what you did instead." in never_fabricate
    )


def test_a_refusals_reason_is_passed_on_as_written() -> None:
    # Live run 2026-11-18-08-45-35-29198: the chat blamed a filled-password refusal on loopback
    # addresses. Grok Bot: "quote the host's reason as written" (grok-re
    # system-prompt/tools-all/TOOLS.md:243), "If the tool refuses, tell the user the reason it
    # gives" (TOOLS.md:1038).
    never_fabricate = _section(chat(), "Never fabricate data")

    assert (
        "Quote a refusal's reason as written, a Subagent's too, never a cause it didn't give."
        in never_fabricate
    )


def test_the_chat_may_say_a_password_box_is_empty_or_filled() -> None:
    # The page view shows a password box as empty or as filled with its value hidden, as Grok
    # Bot's does (sand-browser-driver.mjs:1686-1702), so "empty" is true when said; Grok Bot's
    # chat has no rule against it.
    security = _section(chat(), "Security")

    assert "empty or filled" not in security
