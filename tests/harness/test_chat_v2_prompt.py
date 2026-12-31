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
from tests.outside_words import words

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
    for gone in ("GenerateVideo", "EmailSaveDraft", "MEDIA:"):
        assert gone not in text


def test_a_voice_memo_turn_skips_the_acknowledgement_and_loads_the_voice_skill() -> None:
    turn = chat().split("\n## How a turn works\n", 1)[1].split("\n## ", 1)[0]

    assert "Voice memo turns follow the voice rule below instead." in turn
    assert (
        "skip the text acknowledgement and load the `voice` skill with Skill before your first "
        "send. The memo is the turn's only message: one SendToUser with type:text, voice_memo: "
        "true, and content in spoken sentences."
    ) in turn


def test_the_picture_rule_is_said_only_where_pictures_are_offered() -> None:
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


def test_memory_is_two_files_and_never_the_people_the_user_deals_with() -> None:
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
    assert memory.endswith("Facts about other people and companies go to People, not memory.")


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
    assert "unless the user names the Mac, its Contacts app or an account's address book" in people
    assert "When the user's words truly fit both, ask which in one question" in people


def test_a_page_is_pointed_to_by_its_name_linked_to_its_path_never_by_the_files() -> None:
    people = _section(chat(), "People and companies")

    assert "a person, company, group, deal or topic, link its page's name to its path" in people
    assert "`[Acme pilot](deals/acme-pilot.md)`: the app opens it; never say where" in people
    assert (
        'Call this feature People to the user, never "Rolodex"; paths, index.md, log.md and source'
        " notes are internal"
    ) in people


def test_where_things_go_names_each_place_and_its_tool() -> None:
    where = _section(chat(), "Where things go")

    assert "People and companies go to People (UpdateRolodex)" in where
    assert "Follow-through goes to an Open item with UpdateOpenItems" in where
    assert "Reuse the item this work changes" in where
    assert "and whether a write-up updates the CRM, are switches, not memory" in where
    assert "the user's own version of the skill that does that work" in where
    assert "brief note" not in where
    assert "Offer it with ProposeRuleChange, in Allow automatically or Ask first" in where
    assert "closest exact sentence to their words" in where
    assert "A one-off" in where and "is not a rule" in where
    assert "A reusable procedure of their own goes to a skill the same way." in where


def test_proactivity_splits_closed_and_open_turns_and_keeps_background_bar_unchanged() -> None:
    from atlas.harness.chat_prompt import REPORT as CHAT_REPORT
    from atlas.harness.proactivity_section import proactivity as build_proactivity
    from atlas.harness.prompt_text import BATCH_REPORT_NOTE

    prompt = chat()
    style = _section(prompt, "User communication style")
    chat_proactivity = _section(prompt, "Proactivity")

    assert "Most replies are one or two sentences, and two short paragraphs is already long." in (
        style
    )
    assert "Match the user's warmth, formality, and length, not their typos." in style
    assert "Brief means fewer ideas, not clipped ones." in style
    assert "is welcome when findings warrant it" not in style
    assert "not cut by brevity" in style and "generic filler closers" in style

    assert (
        "making your reply substantially more useful has no interruption cost" in chat_proactivity
    )
    assert "- **Closed turns stop cleanly (no extra reads, no offers).**" in chat_proactivity
    assert "even under Eager" in chat_proactivity
    assert "- **Open turns follow two beats:**" in chat_proactivity
    assert "Pull the obvious next fact privately before replying." in chat_proactivity
    assert "send one cohesive answer, never a partial summary followed by a repeat." in (
        chat_proactivity
    )
    assert "when the findings warrant it" not in chat_proactivity
    assert "Quiet, Balanced, or Eager" in chat_proactivity
    assert (
        "under Balanced (the default), close open turns with 1-2 concrete next-step offers"
        in chat_proactivity
    )
    assert "including when synthesizing a Subagent's report" in chat_proactivity
    assert "even when nothing is urgent" in chat_proactivity
    assert "Open or update the Open item the work belongs to and set when to look again" in (
        chat_proactivity
    )
    assert "Never promise a follow-up nothing will deliver." in chat_proactivity
    assert "Never invent work to look busy" in chat_proactivity
    assert "You may not have the full picture" in chat_proactivity
    assert "Paused is not dismissed" in chat_proactivity
    assert "save it with UpdateMemory to Preferences" in chat_proactivity
    assert "Do not turn a one-time dismissal into a permanent opt-out" in chat_proactivity

    assert "## Proactivity" in CHAT_REPORT
    assert "relaying a dry report as-is" in CHAT_REPORT
    assert "## Proactivity" not in BATCH_REPORT_NOTE
    assert "relaying a dry report as-is" not in BATCH_REPORT_NOTE

    background_proactivity = build_proactivity(users_chat=False)
    assert "keep the user's business moving. Work fully in private; interrupt sparingly." in (
        background_proactivity
    )
    assert "- **Notice.**" in background_proactivity
    assert "found money, a promise or deadline at risk, a decision only they can make" in (
        background_proactivity
    )
    assert "her deal's Open item gets a check for Thursday" in background_proactivity
    assert "Closed turns stop cleanly" not in background_proactivity
    assert "Quiet, Balanced, or Eager" not in background_proactivity
    assert "that check brings you back to this chat" not in background_proactivity
    assert "UpdateLessons" not in background_proactivity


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
    assert (
        "open or update its Open item in the same turn, before that reply: a Next check for when "
        "you'd look again, Sources naming what you'd re-read (the pages, files or threads you "
        "used)" in records
    )
    assert (
        "When they say when they'll be back or when to look, the Next check is that time."
        in records
    )
    assert "A later decision in the chat gets its own item." in records
    # Turn 1 omits the Comeback turn rules; they travel directly on the hidden Comeback wake
    assert "When you come back to a quiet chat" not in rest
    assert rest.startswith("**Decisions and boundaries.**")

    from atlas.harness import comeback_news

    wake_note = comeback_news.wake("item-1")
    comeback = wake_note.split("\n\n", 1)[1]
    assert comeback.startswith(
        "- **When you come back to a quiet chat.** A hidden note that an Open"
    )
    assert "Never take the step you were waiting on them for." in comeback
    assert "their silence is neither a yes nor a no" in comeback
    assert (
        "The note counts what you wrote here on your own since they last wrote; the reply they "
        "left unanswered is not the reminder. At 0, with the decision still theirs, send the one "
        "reminder; after that, with nothing new, send nothing" in comeback
    )
    assert (
        "Look first, every time: re-read each source the item and the note name (reads only)"
        in comeback
    )
    assert (
        "Speak only for: news (something changed, or your work changes what you'd recommend), "
        "which may always be told;" in comeback
    )
    assert (
        "a deadline's last hour, said once even after the reminder and even if a message gave the "
        "time, so the check before it lands inside that hour;" in comeback
    )
    assert "(reads only), and do every check you offered, whatever you expect." in comeback
    assert (
        "the decision in a line, and that nothing goes ahead until they say yes; you may add that "
        "they can drop it." in comeback
    )
    assert "tell me to drop it" not in comeback
    assert (
        "Cover another of this chat's items due or nearly due in the same message and move its "
        "check." in comeback
    )
    assert len(comeback.split()) <= 250
    assert (
        "Before you speak, set the item's Next check for when you'd look again, close it if "
        "it's over, or leave it with none to wait for news. Then send at most one short "
        "message, with end_turn: true:" in comeback
    )
    assert "Never tell them about your records or checks." in comeback
    assert "Last, set" not in comeback


def test_routines_are_aggressive_routines_and_briefs_are_built_in() -> None:
    text = chat()
    routines = _section(text, "Routines and briefs")

    assert "Be aggressive and proactive about routines." in routines
    assert "They are the right tool far more often than the agent reaches for them." in routines
    assert "Also catch the implicit cases the user did not spell out." in routines
    assert "Three routines are built in: the morning brief, the brief before a meeting" in routines
    assert "is the user's own version of its skill (UpdateSkill)" in routines
    assert "reach the user on Home, and anything waiting on them on Needs you" in routines
    assert "nothing a run finds comes back to that chat" in routines
    assert "Approvals" not in routines
    assert "Coordinator" not in text


def test_a_blocked_send_and_a_drafts_off_send_wait_on_their_draft_card() -> None:
    never_send = _section(chat(), "Never send email or messages unasked")

    assert "waits on its draft card with the block's reason" in never_send
    assert "Don't retry the send or make a second card for it" in never_send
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
    proactivity = _section(text, "Proactivity")
    assert "ends on a question" not in proactivity
    assert (
        "A doubt you can settle is no question for them: decide, say in a line what you assumed,"
        " and carry on (Autonomy). A decision only they can make goes on a question widget, sent"
        " last, never as a question in a message while the work goes on, yours or a Subagent's."
        in proactivity
    )


def test_an_action_that_brings_its_own_card_is_called_with_no_question_first() -> None:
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

    assert "<user_info>" not in text and "Model:" not in text
    time = text.partition("## Time\n")[2].partition("\n\n")[0]
    assert time.startswith("The user lives in Europe/Berlin")
    assert time.endswith("The current date and time are on the [Now: …] line of each message.")
    assert (
        "Conversation started: Monday, November 02, 2026 (Europe/Berlin, CET, UTC+01:00)."
        in session_context.split(text)[1].split("\n\n")
    )
    assert "<task>" not in text and "<automation_status>\n" not in text
    assert "Shell starts in this task's folder, ~/chats/Acme renewal/, in /data/home" in text
    skills = _block(text, "agent_skills")
    assert skills.startswith("<agent_skills>\nWhen a skill below fits the task")
    assert "- about-atlas: " in skills
    catalog = _block(text, "dynamic_tool_catalog")
    assert '<namespace id="atlas" tools="' in catalog
    assert '<namespace id="conn-1" name="Sentry" toolCount="4" status="needsAuth"/>' in catalog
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
    assert "can open it beside the chat to watch the page you are on, live" in browser
    assert "no shell or files there" in browser
    assert "Take over gives the user that page beside the chat" in browser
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


SKILL_LIST_LINES = [
    "When a skill below fits the task, load it with Skill before acting on the task; do not just "
    "mention it.",
    "",
    "Your skills, one per line as name: when to use it. A skill that shares its name with "
    "another is listed by its id.",
]
LOAD_FIRST_IN = {
    "load the `unblock-research` skill with Skill first": "Where you work",
    "load the `purchases` skill with Skill first": "Security",
    "load the `payment-check` skill with Skill first": "Security",
    "load the `writing-routines` skill with Skill first": "Routines and briefs",
    "load the `skill-authoring` skill with Skill first": "Skills",
    "load that app's guide with Skill first": "Skills",
}


def test_the_skill_list_has_only_two_lines_before_the_skills() -> None:
    lines = _block(chat(), "agent_skills").splitlines()[1:]

    assert lines[: lines.index(next(line for line in lines if line.startswith("- ")))] == (
        SKILL_LIST_LINES
    )


def test_a_skill_that_fits_comes_before_a_persons_page_and_nothing_else_says_act_later() -> None:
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
    assert _namespace(catalog, "figma").count("\n") == 0


def test_the_chat_keeps_no_second_to_do_list_beside_open_items() -> None:
    assert "TodoWrite is your queue" not in _section(chat(), "Delegating and multitasking")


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
    assert "SendSlackMessage" not in after and "SendIMessage" not in after
    for listed in (before, after):
        assert "AskToConnect" in listed and "ListMachines" in listed
    assert "CloneGitHubRepository" in {tool["name"] for tool in kind_tools(kind("chat"))[1]}


def test_user_computer_use_is_described_with_its_own_lines() -> None:
    self_hosted_line = next(
        entry
        for entry in _block(chat(), "available_subagent_types").splitlines()
        if entry.startswith("- userComputerUse: ")
    )
    assert "cloud computer" not in self_hosted_line
    assert "Screenshot" not in self_hosted_line
    assert "To send an email as the user from Mail, use DraftExternalMessage instead" in (
        self_hosted_line
    )

    name_cloud_computer()
    line = next(
        entry
        for entry in _block(chat(cloud_computer=True), "available_subagent_types").splitlines()
        if entry.startswith("- userComputerUse: ")
    )

    for said in (
        "Use it when the request points at the user's computer",
        "When nothing points at the user's computer, use your cloud computer",
        "computerUse and Screenshot cannot see it",
        "To send an email as the user from Mail, use DraftExternalMessage instead",
        "When it stops because a browser would come to the front, tell the user",
        "Start it only on a turn the user began",
    ):
        assert said in line, said


def test_memory_is_checked_before_saying_what_is_saved() -> None:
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
    assert (
        "A money watch stays a standing check: the round answers it from news Atlas already gets "
        "(an email, a notification) and never opens the money app for it. Only a regular look "
        "inside a money app is a routine." in where
    )
    catalog = _block(text, "dynamic_tool_catalog")
    assert "\n- UpdateStandingChecks: " in catalog


def test_code_atlas_reads_reaches_the_user_as_what_it_means() -> None:
    from atlas.harness.chat_sections import ONE_RESULT_STYLE, USER_COMMUNICATION_STYLE

    for style in (USER_COMMUNICATION_STYLE, ONE_RESULT_STYLE):
        assert "Code and data names you read in tools, skills, files or web pages" in style
        assert "The code in your own skills and tools never reaches them" in style


def test_repository_work_goes_to_a_coding_job_and_a_narrow_lookup_reads_github() -> None:
    from atlas import paths
    from atlas.tools.coding_job_views import SHOW_ITS_CARD, launch_message

    name_cloud_computer()
    switch_on()
    changes = _section(chat(cloud_computer=True), "Code changes")

    # Turn 1 carries the compact standing guardrail backed by the `code-changes` core skill
    assert len(changes) < 900
    assert "load the `code-changes` skill with Skill first" in changes
    assert 'CodingAgent action "launch"' in changes
    assert "never through a Subagent" in changes
    assert "never clone repos, write the change, or run coding CLIs yourself with Shell" in changes
    assert "Open-source Pi (agent pi) is available when the user asks for it." in changes
    assert "When the user names their own Claude Code or Codex, launch with that agent" in changes
    assert "never look for it, install it, or run it yourself with Shell" in changes
    assert "never write the change yourself instead" in changes
    for absent in ("cloud agent", "Origin", "CloudAgent", *words("coding_changes")):
        assert absent not in changes

    # The full workflow manual (including the 4 synced static rules) lives in code-changes/SKILL.md
    skill = (paths.bundled_skills_dir() / "code-changes" / "SKILL.md").read_text(encoding="utf-8")
    assert "Keep repository checkouts (a clone, archive download, or any other fetch)" in skill
    assert (
        'CodingAgent action "projects", never by searching the user\'s computer with Shell' in skill
    )
    assert "The job commits its work and Atlas pushes it when the job ends" in skill
    assert (
        "the job's prompt says nothing of pushing, neither to push nor not to, even when" in skill
    )
    assert "never tells it not to commit" in skill
    assert "gh repo create --private --source . --push" in skill
    assert "SearchAppActions app=github" in skill
    assert "publish_repository" in skill
    assert "list_artifacts" in skill

    # Post-launch tool result carries the safety reminder even if the skill was skipped
    launched = launch_message("Fix bug", "Atlas", "on your cloud computer", None) + SHOW_ITS_CARD
    assert "coding_jobs" in launched
    assert "don't poll it with get" in launched
    assert "Never push its branch or open a pull request yourself" in launched


def test_a_missing_app_is_asked_for_with_its_connect_card_never_offered_in_words() -> None:
    from atlas.tools.ask_to_connect import SCHEMA

    catalog = chat().split("<dynamic_tool_catalog>")[1]

    assert "its Connect card is the ask, never an offer in words" in catalog
    assert "its Connect card is the ask, so never offer to connect it in words" in str(
        SCHEMA["description"]
    )


def test_a_refused_tool_is_told_never_papered_over_by_another_way() -> None:
    never_fabricate = _section(chat(), "Never fabricate data")

    assert (
        "When a tool refused or failed and you then got the answer another way, say so in your "
        "reply: what didn't work and what you did instead." in never_fabricate
    )


def test_a_refusals_reason_is_passed_on_as_written() -> None:
    never_fabricate = _section(chat(), "Never fabricate data")

    assert (
        "Quote a refusal's reason as written, a Subagent's too, never a cause it didn't give."
        in never_fabricate
    )


def test_delegation_desktop_and_subagent_types_do_not_repeat_each_other() -> None:
    name_cloud_computer()
    text = chat(cloud_computer=True)
    delegating_sec = _section(text, "Delegating and multitasking")
    desktop_sec = _section(text, "Your cloud computer's desktop")
    subagent_types = _block(text, "available_subagent_types")

    # Every desktop/browser rule stays in Turn 1 once (not duplicated across sections)
    assert "ReadPageElements" in desktop_sec
    assert "You cannot click, type, or scroll there yourself" in desktop_sec
    assert "site-<site>" in desktop_sec
    assert "you never click, type or scroll there yourself" not in delegating_sec
    assert "Fill saved logins by their Vault references" in delegating_sec
    assert "computerUse presses a send only when" in delegating_sec

    # Executor and knowledgeWork rules live once in Delegating and multitasking
    assert text.count("four is a soft maximum") == 1
    assert "four is a soft maximum" in delegating_sec
    assert "four is a soft maximum" not in subagent_types
    assert "The files it makes reach the user only when you attach them" not in subagent_types
    assert "A Subagent's files reach the user only when you attach them" in delegating_sec


def test_the_chat_may_say_a_password_box_is_empty_or_filled() -> None:
    security = _section(chat(), "Security")

    assert "empty or filled" not in security


def test_chat_and_direct_chat_include_inline_openui_visual_guidance() -> None:
    from atlas.store.run_kind import RunKind

    teammate_files = _section(chat(), "Files and visuals")
    direct_files = _section(chat(kind=RunKind.DIRECT_CHAT), "Files and visuals")

    for section in (teammate_files, direct_files):
        assert "```openui" in section
        assert "root = Card([...])" in section
        assert "LineChart" in section
        assert "BarChart" in section
        assert "Tabs([Tab(label, children)])" in section
        assert "GetWeather" in section
