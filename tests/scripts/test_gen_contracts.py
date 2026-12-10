"""scripts/gen_contracts.py: the desktop's generated contract is current and carries the wire's
constants."""

from typing import Literal

import pytest
from gen_contracts import HEADER, OUTPUT, Guards, declare, render
from pydantic import BaseModel, Field

from atlas.api.contracts import compose, desktop_glances
from atlas.api.contracts.account import AccountView
from atlas.app_sites import APP_SITES
from atlas.bearer import BEARER_SUBPROTOCOL
from atlas.card_kinds import KINDS, facts, in_family
from atlas.compose.blocklist import BLOCKED_APPS, BLOCKED_HOSTS
from atlas.harness import app_act_reading
from atlas.home_paths import OWN_FOLDERS
from atlas.store import message_files
from atlas.tool_names import OLD_TOOL_NAMES


def test_the_desktops_generated_contract_matches_the_python_contracts() -> None:
    assert OUTPUT.read_text() == render(), "stale: run `uv run python scripts/gen_contracts.py`"


def test_the_generated_contract_names_the_bearer_prefix_the_engine_accepts() -> None:
    assert f'export const BEARER_SUBPROTOCOL = "{BEARER_SUBPROTOCOL}";' in render()


def test_the_generated_contract_types_every_frame_the_engine_sends() -> None:
    assert (
        "export type ServerFrame = RpcSuccess | RpcFailure | EventFrame | ProfileEventFrame;"
        in render()
    )


def test_a_union_too_long_for_a_line_is_laid_out_one_member_a_line_as_prettier_does() -> None:
    kinds = (
        'export type ApprovalKind =\n  | "email.send"\n  | "calendar.change"\n'
        '  | "google.request"\n  | "microsoft.request"\n  | "slack.send"\n'
        '  | "crm.change"\n  | "notes.append"\n'
        '  | "imessage.send"\n  | "credits.spend"\n  | "instantly.send"\n'
        '  | "browser.send"\n  | "app.launch"\n  | "finance.write"\n  | "finance.buy"\n'
        '  | "tool.action"\n  | "sales.quote"\n  | "rule.change"\n  | "auto_review.action"\n'
        '  | "mac_app.use"\n'
        '  | "screen_control.lease"\n'
        '  | "skill.save"\n'
        '  | "lessons.offer";\n'
    )

    assert kinds in render()


def test_the_generated_contract_carries_the_one_capture_blocklist() -> None:
    rendered = render()

    assert "export const CAPTURE_BLOCKLIST = {" in rendered
    for app in BLOCKED_APPS:
        assert f'    "{app}",\n' in rendered
    for host in BLOCKED_HOSTS:
        assert f'    "{host}",\n' in rendered


def test_the_generated_contract_carries_every_apps_signed_in_hosts() -> None:
    rendered = render()

    assert "export const APP_SITES = {" in rendered
    assert '  google: [\n    "mail.google.com",\n' in rendered
    for hosts in APP_SITES.values():
        for host in hosts:
            assert f'"{host}"' in rendered


def test_the_desktops_generated_contract_holds_the_engines_held_actions_and_no_others() -> None:
    declaration = (
        OUTPUT.read_text()
        .split("export const HELD_ACTIONS: readonly ApprovalKind[] = [\n")[1]
        .split("];")[0]
    )

    assert declaration.splitlines() == [f'  "{kind}",' for kind in sorted(in_family("held_action"))]


def test_the_generated_contract_carries_each_card_kinds_facts_the_app_reads() -> None:
    declaration = render().split("export const KIND_FACTS:")[1].split("\n};")[0]

    for kind in KINDS:
        each = facts(kind)
        shown = declaration.split(f'  "{kind}": {{\n')[1].split("\n  },")[0]
        providers = ", ".join(f'"{provider}"' for provider in each.account_providers)
        assert shown.splitlines() == [
            f'    family: "{each.family}",',
            f"    messagesSomeone: {str(each.messages_someone).lower()},",
            f"    staysWithTheUser: {str(each.stays_with_the_user).lower()},",
            f"    launchesCampaign: {str(each.launches_campaign).lower()},",
            f"    publishes: {str(each.publishes).lower()},",
            f"    accountProviders: [{providers}],",
        ]


def test_campaign_requirement_arrays_have_the_desktop_formatter_layout() -> None:
    declaration = render().split("export interface CampaignRoute {")[1].split("}")[0]
    assert '  requirements: (\n    | "prospecting"\n' in declaration
    assert '    | "crm"\n  )[];' in declaration


def test_the_generated_contract_carries_the_kinds_of_file_a_message_may_carry() -> None:
    declaration = render().split("export const MESSAGE_FILES = {")[1].split("} as const;")[0]

    assert f"  perMessage: {message_files.PER_MESSAGE},\n" in declaration
    assert f"  mostBytes: {message_files.MAX_BYTES},\n" in declaration
    for kind in message_files.KINDS:
        shown = declaration.split(f'      word: "{kind.word}",\n')[1].split("\n    },")[0]
        for ending, media_type in kind.endings.items():
            assert f'        "{ending}": "{media_type}",\n' in shown
        assert shown.endswith(f"\n      mostBytes: {kind.most_bytes},")


def test_a_modules_private_base_is_written_only_inside_the_models_built_on_it() -> None:
    rendered = render()
    sign_in = rendered.split("export interface SignInConnectorView {")[1].split("}")[0]

    assert "_ConnectorTile" not in rendered
    assert "export type _Wire" not in rendered
    assert "  offered: boolean;\n" in sign_in
    assert '  connects_by: "sign_in";\n' in sign_in


def test_a_device_ask_carries_the_params_of_its_own_method() -> None:
    assert (
        "export type DeviceAsk = {\n"
        "  [M in DeviceMethod]: {\n"
        '    type: "ask";\n'
        "    id: string;\n"
        "    method: M;\n"
        '    params: DeviceMethods[M]["params"];\n'
        "  };\n"
        "}[DeviceMethod];\n"
    ) in render()


def test_the_gateways_account_answers_get_a_guard_of_their_own_built_from_their_fields() -> None:
    rendered = render()

    assert rendered.startswith(HEADER + "\nimport { type Guard, isFlag, isNumber, isText,")
    assert (
        'export const isAccountProvider: Guard<AccountProvider> = oneOf("google", "microsoft");\n'
        in rendered
    )
    assert (
        "export const isAccountView = shaped<AccountView>({\n"
        "  email: orNull(isText),\n"
        "  signed_in_with: orNull(isAccountProvider),\n"
        "  devices: listOf(isAccountDevice),\n"
        "  shared_key: isFlag,\n"
        "  mac_app: orNull(isText),\n"
        "});\n"
    ) in rendered
    assert rendered.index("export const isAccountDevice =") < rendered.index(
        "export const isAccountView ="
    )
    assert "isProjectView" not in rendered


def test_a_guard_refuses_a_field_it_would_have_to_guess_rather_than_check() -> None:
    class WithDefault(BaseModel):
        email: str | None = None

    class WithMapping(BaseModel):
        seats: dict[str, int]

    class WithLongLine(BaseModel):
        seats_held_in_every_workspace_ever_opened: list[list[list[list[list[list[str | None]]]]]]

    with pytest.raises(TypeError, match=r"WithDefault\.email, a default"):
        Guards((WithDefault,))
    with pytest.raises(TypeError, match="can't guard dict"):
        Guards((WithMapping,))
    with pytest.raises(ValueError, match="shorten it"):
        Guards((WithLongLine,))


def test_the_screen_follows_the_steps_the_engine_names_and_no_old_name() -> None:
    rendered = render()
    start = rendered.index("export const SCREEN_STEPS = {")
    screen_steps = rendered[start : rendered.index("} as const;", start)]

    for tool in ("OpenUrl", "ClickElement", "FillVaultLogin", "OpenCloudComputerApp", "Computer"):
        assert f'"{tool}"' in screen_steps
    for tool in ("Screenshot", "RecordScreen", "Shell"):
        assert f'"{tool}"' not in screen_steps
    assert 'takeOver: "RequestTakeOver"' in screen_steps
    assert not [old for old in OLD_TOOL_NAMES if f'"{old}"' in screen_steps]


def test_a_models_whole_docstring_and_its_fields_descriptions_reach_the_desktop() -> None:
    rendered = render()
    declared = rendered.index("export interface AccountView {")
    doc = rendered[rendered.rindex("/**", 0, declared) : declared]
    screen = rendered.split("export interface ComposeScreen {")[1].split("}")[0]

    assert " ".join(line.lstrip(" */") for line in doc.splitlines()).split() == (
        (AccountView.__doc__ or "").split()
    )
    assert (
        "  /** The browser tab's address, when the front app is a browser. */\n"
        "  url?: string | null;\n"
    ) in screen
    assert all(len(line) <= 100 for line in doc.splitlines())


def test_a_contract_modules_own_constants_reach_the_desktop_by_name_and_imported_ones_dont() -> (
    None
):
    rendered = render()

    assert (
        "/** The longest a Glance's app name, bundle id, title and address may be. */\n"
        f"export const LONGEST_GLANCE_APP = {desktop_glances.LONGEST_GLANCE_APP};\n"
    ) in rendered
    assert f"export const LONGEST_PHRASE = {compose.LONGEST_PHRASE};\n" in rendered
    assert "export const MOST_SECONDS" not in rendered


def test_the_engine_values_the_desktop_reads_are_the_engines() -> None:
    rendered = render()
    send_words = rendered.split("export const SEND_WORDS = {\n")[1].split("} as const;")[0]
    home_folder = rendered.split("export const HOME_FOLDER = {\n")[1].split("} as const;")[0]

    assert send_words == (
        f"  send: [{', '.join(f'"{word}"' for word in sorted(app_act_reading.SEND_WORDS))}],\n"
        f"  takenBack: [{', '.join(f'"{w}"' for w in sorted(app_act_reading.TAKEN_BACK))}],\n"
        f'  goAhead: "{app_act_reading.GO_AHEAD}",\n'
    )
    assert all(f'"{folder}"' in home_folder for folder in OWN_FOLDERS)
    assert '  oldTaskFolder: "^/data/tasks/([0-9a-f]{64})/",\n' in home_folder
    assert f"  chunkBytes: {message_files.CHUNK_BYTES},\n" in rendered
    assert 'export const WHOLE_ENDINGS = [".doc.md", ".canvas.tsx"] as const;\n' in rendered


type Pace = Literal["calm", "busy"]


class PaceWrittenOut(BaseModel):
    pace: Literal["calm", "busy"] = "calm"


class PaceNamed(BaseModel):
    pace: Pace = "calm"


class Tagged(BaseModel):
    type: Literal["tagged"] = "tagged"
    pace: Pace = Field(default="calm", exclude_if=lambda pace: pace == "calm")


def test_a_set_of_words_with_a_default_is_in_what_the_engine_sends_named_or_written_out() -> None:
    # Pydantic writes every default, but one it leaves out while it holds its default.
    for model in (PaceWrittenOut, PaceNamed):
        assert '  pace: "calm" | "busy";' in declare(model)
    assert '  pace?: "calm" | "busy";' in declare(Tagged)


def test_the_desktop_may_leave_out_a_set_of_words_with_a_default_named_or_written_out() -> None:
    for model in (PaceWrittenOut, PaceNamed):
        assert '  pace?: "calm" | "busy";' in declare(model, desktop_sends=True)
    # A tag stays: a union tells its members apart by it.
    assert '  type: "tagged";' in declare(Tagged, desktop_sends=True)
