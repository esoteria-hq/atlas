"""Connecting OpenRouter for pictures without a key to copy: the approval page (`image.sign_in`),
and the browser's return to the sign-in address every account comes back to
(`SignIns.key_finish`), which saves the key OpenRouter makes where a pasted one goes
(`provider_keys`) and has its model make the pictures when nobody else does. The key and the code
stay in the engine: no answer, page or log line holds one
(docs/adr/2026-12-23-openrouter-connects-by-signing-in.md)."""

import asyncio
import logging
import sqlite3
from collections.abc import Callable
from datetime import datetime
from urllib.parse import urlsplit

from atlas import image_models, provider_keys, sign_in_return
from atlas.api import model_setup_cards, sign_in_pages
from atlas.api.contracts.image import ImageSignInResult, ImageSignInView
from atlas.api.live_sessions import LiveSessions
from atlas.api.sign_ins import SIGN_IN_LINK_SECONDS, Refused, Returned
from atlas.connections.reach import Using
from atlas.harness.agent import Agent
from atlas.integrations import image_providers, oauth, openrouter_sign_in
from atlas.integrations.openrouter_sign_in import CREDIT_BY_CARD, KEY_LIMIT_USD
from atlas.sign_in_return import ActionLink, Page, SignInClient
from atlas.store.sign_in_flows import (
    SignInFlow,
    drop_flows,
    flow_waits,
    prune_expired_flows,
    save_flow,
)

logger = logging.getLogger(__name__)

MODEL = image_models.OPENROUTER_NANO_BANANA

_NAME = MODEL.provider.name
_SAID_NO = f"Not connected: you said no on {_NAME}'s page. You can connect from Atlas any time."
_RAN_OUT = (
    f"Not connected: {_NAME}'s approval ran out before Atlas could use it. Connect it again from "
    "Atlas."
)
_NOT_KEPT = (
    f"Not connected: Atlas couldn't save the key {_NAME} made. Delete it at "
    "openrouter.ai/settings/keys, then connect again from Atlas."
)
_NO_ANSWER = f"Not connected: {_NAME} didn't answer. Connect it again from Atlas."


class _NotConnected(Exception):
    """The browser came back and no key came of it: why, in the user's words, and its page's HTTP
    status."""

    def __init__(self, status: int, words: str) -> None:
        super().__init__(words)
        self.status, self.words = status, words


class ImageSignIn:
    """The user's sign-in to OpenRouter: started, waiting for their browser, and come back."""

    def __init__(
        self,
        database: sqlite3.Connection,
        *,
        profile: str,
        clock: Callable[[], datetime],
        on_connected: Callable[[], None] = lambda: None,
    ) -> None:
        self._database = database
        self._profile = profile
        self._clock = clock
        self._on_connected = on_connected
        # Two pages approved at once make one key.
        self._one_at_a_time = asyncio.Lock()
        self._problem: str | None = None

    def start(
        self, public_url: str, relay_port: int | None, client: SignInClient
    ) -> ImageSignInResult:
        """A new approval page, beside any still open: whichever the user approves connects.
        Raises Refused where Atlas has a key already, or the browser couldn't come back."""
        if provider_keys.value(MODEL.key) is not None:
            raise Refused(
                f"Atlas already has an {_NAME} key. Use it, or disconnect it before signing in."
            )
        back = _return_address(public_url, relay_port)
        now = self._now()
        prune_expired_flows(self._database, now=now)
        self._problem = None
        state = sign_in_return.mint_state(self._profile)
        challenge = oauth.pkce()
        save_flow(
            self._database,
            state,
            SignInFlow(
                provider=MODEL.provider.id,
                verifier=challenge.verifier,
                redirect_uri=back,
                started_at=now,
                expires_at=now + SIGN_IN_LINK_SECONDS,
                client=client,
            ),
        )
        url = openrouter_sign_in.approval_page(
            back=back, state=state, challenge=challenge.challenge
        )
        return ImageSignInResult(url=url, shown_as=urlsplit(back).netloc)

    def cancel(self) -> None:
        """Stop waiting: a page approved after this makes no key."""
        drop_flows(self._database, MODEL.provider.id)
        self._problem = None

    def view(self) -> ImageSignInView:
        waits = flow_waits(self._database, MODEL.provider.id, now=self._now())
        pictures = image_models.pictures_for(MODEL, KEY_LIMIT_USD)
        return ImageSignInView(
            waiting=waits and self._problem is None,
            problem=self._problem,
            pays=(
                f"{_NAME}, not Atlas, from an account there with credit on it. {CREDIT_BY_CARD} by "
                f"card, before tax, buys ${KEY_LIMIT_USD}: about {pictures} pictures."
            ),
            asks=(
                f"To let Atlas use your account, up to a ${KEY_LIMIT_USD} limit you can change "
                "there."
            ),
        )

    async def finish(self, flow: SignInFlow | None, returned: Returned) -> Page | None:
        """The page for a browser that came back from OpenRouter; None for any other sign-in's."""
        if flow is None:
            return self._declined(returned)
        if flow.provider != MODEL.provider.id:
            return None
        if not returned.error and not returned.code:
            return sign_in_return.EXPIRED
        async with self._one_at_a_time:
            had_one = provider_keys.value(MODEL.key) is not None
            try:
                if returned.error:
                    raise _NotConnected(200, _SAID_NO)
                if not had_one:
                    await _new_key(returned.code, flow.verifier)
            except _NotConnected as why:
                return self._not_connected(why)
            drop_flows(self._database, MODEL.provider.id)
            self._problem = None
            if image_models.in_use() is None:
                image_models.choose(MODEL)
        self._on_connected()
        return _connected(flow.client, had_one=had_one)

    def _declined(self, returned: Returned) -> Page | None:
        """A no on OpenRouter's page comes back without the state, so any page could send one: it
        ends the wait on screen, and the sign-in itself still counts."""
        if not returned.error or returned.state:
            return None
        if not flow_waits(self._database, MODEL.provider.id, now=self._now()):
            return None
        return self._not_connected(_NotConnected(200, _SAID_NO))

    def _not_connected(self, why: _NotConnected) -> Page:
        self._problem = why.words
        return Page(
            why.status,
            f"{_NAME} couldn't connect",
            why.words,
            kind="error",
            eyebrow="Not connected",
            provider_name=_NAME,
            hint="You can close this tab.",
        )

    def _now(self) -> float:
        return self._clock().timestamp()


async def _new_key(code: str, verifier: str) -> None:
    """Trade the code for the user's key and keep it. Raises _NotConnected."""
    try:
        key = await openrouter_sign_in.exchange(code, verifier)
        # Kept before anything else is asked: it is the user's only copy.
        provider_keys.save(MODEL.key, key)
    except openrouter_sign_in.CodeRefused:
        raise _NotConnected(200, _RAN_OUT) from None
    except openrouter_sign_in.NoAnswer:
        raise _NotConnected(502, _NO_ANSWER) from None
    except OSError as error:
        logger.warning("could not keep the key %s made: %s", _NAME, error)
        raise _NotConnected(500, _NOT_KEPT) from None
    logger.info("connected %s by signing in", _NAME)
    check = await image_providers.check_key(MODEL.provider, key)
    image_providers.heard_credit(MODEL.provider, check.short)


def of_engine(agent: Agent, sessions: LiveSessions, using: Using, *, profile: str) -> ImageSignIn:
    """The profile's sign-in, whose key carries on every chat waiting for an image model."""

    def connected() -> None:
        now = using.clock().timestamp()
        model_setup_cards.carry_on_configured(agent, sessions, using.database, "image", now=now)

    return ImageSignIn(using.database, profile=profile, clock=using.clock, on_connected=connected)


def _return_address(public_url: str, relay_port: int | None) -> str:
    if not sign_in_return.needs_relay(public_url):
        return sign_in_return.own_app_return(public_url.rstrip("/"))
    if relay_port is None:
        raise Refused(
            f"{_NAME}'s page can't come back to Atlas at this address. Connect it from the Atlas "
            "app, or paste a key instead."
        )
    return sign_in_return.own_app_return(f"http://127.0.0.1:{relay_port}")


def _connected(client: SignInClient, *, had_one: bool) -> Page:
    short = image_providers.short_of_credit(MODEL.provider)
    add_credit = None
    if had_one:
        text = f"Atlas already has an {_NAME} key, so it kept that one and made no other."
    elif short == "never_bought":
        text = f"One thing is left: add credit there before your first picture. {CREDIT_BY_CARD} "
        text += f"by card, before tax, buys ${KEY_LIMIT_USD}."
        add_credit = ActionLink("Add credit", MODEL.provider.credit_at)
    else:
        text = "You can go back to Atlas."
    return Page(
        200,
        f"{_NAME} is connected",
        text,
        kind="connected",
        eyebrow="Connected",
        provider_name=_NAME,
        action=add_credit,
        return_href="" if client == "desktop" else sign_in_pages.return_href_for(client),
        hint="You can close this tab.",
    )
