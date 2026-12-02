"""Task-owned retrieval from a checked link or current document, with no supplied URLs."""

import asyncio
import hashlib
import json
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import cast
from urllib.parse import unquote, urlsplit, urlunsplit

from cloud_computer.browser_download_files import safe_name, staging
from cloud_computer.browser_downloads import Transfers
from cloud_computer.browser_errors import ElementGone, NotAllowed, PageStuck
from cloud_computer.browser_proxy import BrowserProxy
from cloud_computer.browser_public_resource import public_resource_stream
from cloud_computer.browser_resource_stream import resource_stream
from cloud_computer.browser_startup import ReadySession
from cloud_computer.contracts import Page, ResourceRequest
from cloud_computer.credentials import refuse_filled_credentials
from cloud_computer.visual_world import VisualWorld, visual_world

_LINK = """function() {
 if (!this.isConnected || this.tagName !== 'A' || !this.href || this.href.length>8192) return '';
 return JSON.stringify({url:this.href,name:(this.getAttribute('download') || '').slice(0,1024),
 label:(this.getAttribute('aria-label') || this.innerText || '').slice(0,1000),
 title:document.title.slice(0,1000)});
}"""
_DOCUMENT = """function() {
 if (this !== document || ['text/html','application/xhtml+xml'].includes(document.contentType))
   return '';
 return JSON.stringify({url:document.URL,name:'',label:'Current document',origin:self.origin,
 title:document.title.slice(0,1000)});
}"""


@dataclass(frozen=True)
class ResourceSource:
    backend: int
    target: str
    frame: str
    loader: str
    url: str
    name: str
    digest: str
    context: dict[str, object]


class Resources:
    def __init__(
        self,
        started: Callable[[], ReadySession],
        element: Callable[[ReadySession, int], Awaitable[int]],
        capture: Callable[[], Awaitable[None]],
        act: Callable[[Callable[[ReadySession], Awaitable[None]]], Awaitable[Page]],
        transfers: Transfers,
        control_epoch: Callable[[], int],
        seconds: float,
        proxy: BrowserProxy | None = None,
    ) -> None:
        self._started, self._element, self._capture, self._act = started, element, capture, act
        self._transfers, self._control_epoch, self._seconds = transfers, control_epoch, seconds
        self._proxy = proxy

    async def source(self, request: ResourceRequest) -> ResourceSource:
        """Bind a current link or the document itself; never expose queries or cookies."""
        async with asyncio.timeout(self._seconds):
            session = self._started()
            await self._capture()
            async with visual_world(session) as world:
                if request.ref is None:
                    document_tree = await world.cdp.cdp_client.send.DOM.getDocument(
                        params={"depth": 0}, session_id=world.cdp.session_id
                    )
                    backend = document_tree["root"]["backendNodeId"]
                else:
                    backend = await self._element(session, request.ref)
                raw = await world.call(backend, _DOCUMENT if request.ref is None else _LINK)
                if not raw:
                    if request.ref is None:
                        raise NotAllowed(
                            "The current document is an HTML page. Use its actual Raw/Download "
                            "link or Download/Export control instead of downloading the page."
                        )
                    raise NotAllowed("Fetch a file from a numbered link in the current document.")
                facts = cast(dict[str, str], json.loads(raw))
                tree = await world.cdp.cdp_client.send.Page.getFrameTree(
                    session_id=world.cdp.session_id
                )
                frame = tree["frameTree"]["frame"]
                try:
                    url, document = urlsplit(facts["url"]), urlsplit(frame["url"])
                    source = urlsplit(url.path) if url.scheme == "blob" else url
                    if (
                        document.scheme not in {"http", "https"}
                        or url.username
                        or url.password
                        or source.username
                        or source.password
                        or source.scheme not in {"http", "https"}
                        or (source.scheme, source.hostname, source.port)
                        != (document.scheme, document.hostname, document.port)
                    ):
                        raise NotAllowed(
                            "Use a same-origin HTTP(S) or current-document blob resource."
                        )
                except ValueError:
                    raise NotAllowed("The observed resource has an unsupported address.") from None
                name = safe_name(
                    request.name
                    or facts["name"]
                    or unquote(source.path.rsplit("/", 1)[-1])
                    or "download"
                )
                if request.name is not None and name != request.name:
                    raise NotAllowed("Use a plain download filename within 220 UTF-8 bytes.")
                public = (
                    urlunsplit((url.scheme, url.netloc, url.path, "", ""))
                    if url.scheme != "blob"
                    else "blob:" + document.scheme + "://" + document.netloc
                )
                context: dict[str, object] = {
                    "operation": "fetch_observed_file",
                    "url": urlunsplit((document.scheme, document.netloc, document.path, "", "")),
                    "title": facts["title"],
                    "tag": "DOCUMENT" if request.ref is None else "A",
                    "resource": public,
                    "name": name,
                    "label": facts["label"],
                    "max_bytes": request.max_bytes,
                    "source_document": frame["id"] + ":" + frame["loaderId"],
                    "ref": request.ref,
                    "credentials": "omit" if facts.get("origin") == "null" else "same-origin",
                }
                signature = {
                    **context,
                    "url": facts["url"],
                    "node": backend,
                    "target": world.cdp.target_id,
                }
                digest = hashlib.sha256(json.dumps(signature, sort_keys=True).encode()).hexdigest()
                await self._capture()
                return ResourceSource(
                    backend,
                    world.cdp.target_id,
                    frame["id"],
                    frame["loaderId"],
                    facts["url"],
                    name,
                    digest,
                    context,
                )

    async def evidence(self, request: ResourceRequest) -> dict[str, object]:
        source = await self.source(request)
        return {"digest": source.digest, "context": source.context}

    async def fetch(self, request: ResourceRequest, validate: Callable[[], None]) -> Page:
        """Keep source validation, one GET, cleanup and outcome reading in one original budget."""
        try:
            async with asyncio.timeout(self._seconds):
                return await self._fetch(request, validate)
        except TimeoutError:
            raise PageStuck(
                "Resource transfer timed out. Inspect retained status; do not repeat it blindly."
            ) from None

    async def _fetch(self, request: ResourceRequest, validate: Callable[[], None]) -> Page:
        """Dispatch one bounded GET and retain only completed bytes; never replay after loss.

        Polling uses existing retained download receipts. Partial/time-limited/cancelled reads
        leave a failed/unknown receipt and no completed file. Native redirects are all refused.
        """
        source = await self.source(request)
        if not request.expected_evidence or source.digest != request.expected_evidence:
            raise ElementGone("Check this observed resource's exact scope before fetching it.")
        epoch = self._control_epoch()
        before = {row.id for row in self._transfers.status().downloads}

        async def transfer(session: ReadySession) -> None:
            def authority() -> None:
                validate()
                if epoch != self._control_epoch():
                    raise ElementGone(
                        "Task/control changed during the transfer; do not repeat it blindly."
                    )

            authority()
            await self._transfers.bind(session)
            authority()
            identity = self._transfers.begin(source.name)
            try:
                async with asyncio.timeout(min(20, self._seconds - 1)):
                    async with visual_world(session) as world:
                        await self._check(world, session, source, authority)
                        with staging(self._transfers.downloads, identity) as output:
                            if source.context["credentials"] == "omit":
                                if self._proxy is None:
                                    raise NotAllowed("The guarded browsing route is unavailable.")
                                stream = public_resource_stream(
                                    self._proxy.port, source.url, request.max_bytes, authority
                                )
                            else:
                                stream = resource_stream(
                                    world, source.backend, source.url, request.max_bytes, authority
                                )
                            async with stream as reader:
                                received = 0
                                while True:
                                    data, done, total = await reader.read(authority)
                                    await self._check(world, session, source, authority)
                                    received += len(data)
                                    if received > request.max_bytes:
                                        raise NotAllowed("Resource exceeded its byte limit.")
                                    output.write(data)
                                    self._transfers.update(identity, received, total)
                                    if done:
                                        output.flush()
                                        os.fsync(output.fileno())
                                        break
                            await self._check(world, session, source, authority)
                            await self._transfers.complete(identity)
            except NotAllowed:
                self._transfers.fail(
                    identity, "Transfer failed, exceeded its limit or was incomplete."
                )
            except BaseException:
                self._transfers.fail(
                    identity,
                    "Transfer interrupted; completion is uncertain. "
                    "Inspect status before continuing.",
                    unknown=True,
                )
                raise

        if request.ref is None:
            await transfer(self._started())
            page = Page(
                url=str(source.context["url"]),
                title=str(source.context["title"]),
                snapshot="",
                download_status=self._transfers.status().downloads,
            )
        else:
            page = await self._act(transfer)
        return page.model_copy(
            update={"download_updates": self._transfers.completed_after(before, [])}
        )

    async def _check(
        self,
        world: VisualWorld,
        session: ReadySession,
        source: ResourceSource,
        authority: Callable[[], None],
    ) -> None:
        authority()
        if session.agent_focus_target_id != source.target:
            raise ElementGone("The resource's original tab changed during transfer.")
        tree = await world.cdp.cdp_client.send.Page.getFrameTree(session_id=world.cdp.session_id)
        frame = tree["frameTree"]["frame"]
        if frame["id"] != source.frame or frame["loaderId"] != source.loader:
            raise ElementGone("The resource's original document changed during transfer.")
        raw = await world.call(
            source.backend, _DOCUMENT if source.context["ref"] is None else _LINK
        )
        if not raw or json.loads(raw)["url"] != source.url:
            raise ElementGone("The resource's original link changed during transfer.")
        await refuse_filled_credentials(await session.must_get_current_page())
        authority()
