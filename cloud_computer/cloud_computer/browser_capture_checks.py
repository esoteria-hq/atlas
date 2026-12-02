"""Refusing to capture a task's page while it holds a filled protected field: before a picture, a
script, a native app's opening, observation or action, and Hand back."""

from cloud_computer import browser_session_state
from cloud_computer.browser_startup import ReadySession as BrowserSession
from cloud_computer.credentials import refuse_filled_credentials


async def check_capture(session: BrowserSession, give_up_after: float) -> None:
    """Refuse a page holding any filled protected field, one the private fill typed included."""
    page = await browser_session_state.private_page(session, give_up_after)
    await refuse_filled_credentials(page, give_up_after=give_up_after)
