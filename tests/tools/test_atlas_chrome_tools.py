"""Which tools a profile is offered by where Atlas browses: with Atlas's Chrome, every tool whose
calls reach only the browser, the user's take-over and the task's claim; with a whole cloud
computer, those and Shell, files, the Screen's pictures and recordings, coding jobs and the rest."""

from atlas.store import vault
from atlas.tools.declarations import declared_now
from atlas.tools.registry import registered_names
from tests.api.cloud_computers import name_atlas_chrome, name_cloud_computer

# What Atlas's Chrome adds to a profile with no browser at all.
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
        "RequestCardPurchase",
        # With no Tavily key, web search and page reading go through the browser.
        *("WebSearch", "WebFetch"),
    }
)
WEB_TOOLS = frozenset({"WebSearch", "WebFetch"})
# What only a whole cloud computer adds: its commands, its desktop, the files a page takes or
# gives, the secrets its commands read, and the password managers its Chrome loads. (Shell, the
# file tools and Screenshot are offered without one: they reach the user's Mac or say what to do.)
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

    # With no Tavily key, only Atlas's Chrome reads the web: a cloud computer's profile is
    # offered the web tools with the key alone, as it always was.
    assert with_chrome - WEB_TOOLS <= with_computer
    assert not with_computer & WEB_TOOLS
    assert with_computer - with_chrome >= WHOLE_COMPUTER_TOOLS


def test_a_hosted_profile_is_offered_the_same_tools_whether_or_not_atlas_chrome_is_named() -> None:
    name_cloud_computer()
    hosted = _offered()

    name_atlas_chrome()

    assert _offered() == hosted
