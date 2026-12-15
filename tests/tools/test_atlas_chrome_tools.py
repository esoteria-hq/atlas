"""Which tools a profile is offered by where Atlas browses: Atlas's Chrome, or a whole cloud
computer."""

from atlas.store import vault
from atlas.tools.declarations import declared_now
from atlas.tools.registry import registered_names
from tests.api.cloud_computers import name_atlas_chrome, name_cloud_computer

BROWSER_TOOLS = frozenset(
    {
        *("OpenUrl", "ReadPageElements", "ClickElement", "ReadPageText", "SearchPage"),
        *("FindPageElements", "ListElementOptions", "DragElement", "TypeIntoElement"),
        *("SelectOption", "PressKey", "ScrollPage", "GoBack", "MoveInHistory", "WaitForPage"),
        *("ProposeElementClick", "ManageBrowserTabs", "LookAtPage", "RequestTakeOver"),
        *("AnswerPageDialog", "LocatePageTarget", "ClickPoint", "DragPoint"),
        *("ListPageRegions", "ReadPageRegion", "RunBrowserCode", "FillBrowserForm"),
        *("ReadPageDiagnostics", "RequestUserForm", "RemapSecureFormFields"),
        *("ReportSignedIn", "LeaveLoginCard", "FillSentValue", "EnterSignInCode"),
        *("GetOnePasswordStatus", "RequestOnePasswordLogins", "FillOnePasswordLogin"),
        "RequestCardPurchase",
        *("WebSearch", "WebFetch"),
    }
)
WEB_TOOLS = frozenset({"WebSearch", "WebFetch"})
WHOLE_COMPUTER_TOOLS = frozenset(
    {
        *("AwaitShell", "Computer", "AttachFileToElement", "FetchPageFile", "ListDownloads"),
        *("CopyToCloudComputer", "UsePasswordManager", "RequestSecret"),
    }
)


def _offered() -> frozenset[str]:
    return frozenset(
        name
        for name in registered_names()
        if (tool := declared_now(name)) is not None and (tool.check_fn is None or tool.check_fn())
    )


def test_atlas_chrome_offers_the_browser_tools_and_nothing_that_needs_a_whole_computer() -> None:
    nothing = _offered()
    name_atlas_chrome()

    with_chrome = _offered()

    vault_fill: set[str] = {"FillVaultLogin"} if vault.available() else set()
    assert with_chrome - nothing == BROWSER_TOOLS | vault_fill
    assert not with_chrome & WHOLE_COMPUTER_TOOLS
    assert not nothing - with_chrome


def test_a_whole_cloud_computer_offers_its_own_tools_beside_the_browsers() -> None:
    name_atlas_chrome()
    with_chrome = _offered()
    name_cloud_computer()

    with_computer = _offered()

    assert with_chrome - WEB_TOOLS <= with_computer
    assert not with_computer & WEB_TOOLS
    assert with_computer - with_chrome >= WHOLE_COMPUTER_TOOLS


def test_a_hosted_profile_is_offered_the_same_tools_whether_or_not_atlas_chrome_is_named() -> None:
    name_cloud_computer()
    hosted = _offered()

    name_atlas_chrome()

    assert _offered() == hosted
