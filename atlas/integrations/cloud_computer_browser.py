"""Browser reads and retained transfer status through the authenticated cloud transport."""

from collections.abc import Awaitable, Callable
from typing import Any

from atlas.integrations.cloud_computer_answers import action_answer, response_object
from atlas.integrations.cloud_computer_file_transport import FileSender
from atlas.integrations.cloud_computer_types import Asker, Page, Picture, page_from_response


class BrowserReads:
    def __init__(
        self,
        post: Callable[[str, Asker, dict[str, Any]], Awaitable[dict[str, Any]]],
        send: FileSender,
    ) -> None:
        self._post = post
        self._send = send

    async def found(self, action: str, body: dict[str, Any], asker: Asker) -> str:
        """Bounded page search/find/options, with their normal execution and privacy checks."""
        return str((await self._post(f"/browser/{action}", asker, body)).get("text") or "")

    async def read_page(self, asker: Asker, start: int = 0) -> dict[str, Any]:
        """Read the live browser's bounded Markdown page; retain chunk continuation."""
        return await self._post("/browser/read", asker, {"start": start})

    async def picture(self, asker: Asker, *, numbered: bool = False) -> Picture:
        """Transient protected picture; numbers share the driver's observed references."""
        answer = await self._post("/browser/picture", asker, {"numbered": numbered})
        return Picture(url=str(answer["url"]), title=str(answer["title"]), jpeg=str(answer["jpeg"]))

    async def downloads(self, asker: Asker) -> dict[str, Any]:
        """Read a retained receipt without claiming execution or allocating a browser."""
        response = await self._send(
            "/downloads/status",
            asker.identity_fields(),
            session_id=asker.session_id,
            before_dispatch=asker.before_dispatch,
        )
        return action_answer("/downloads/status", response, response_object(response))

    async def diagnostics(self, asker: Asker) -> dict[str, Any]:
        """Read classified failures; observation never retries website actions."""
        return await self._post("/browser/diagnostics", asker, {})

    async def regions(self, asker: Asker, most: int = 30) -> dict[str, Any]:
        """Discover bounded opaque scopes over the task's current rich DOM observation."""
        return await self._post("/browser/regions", asker, {"max_regions": most})

    async def read_region(self, body: dict[str, Any], asker: Asker) -> dict[str, Any]:
        """Read a bounded original region; source/revision changes require fresh discovery/read."""
        return await self._post("/browser/read-region", asker, body)

    async def resource_evidence(
        self, ref: int | None, limit: int, asker: Asker, name: str | None = None
    ) -> dict[str, Any]:
        return await self._post(
            "/browser/resource-evidence",
            asker,
            {"ref": ref, "max_bytes": limit, **({"name": name} if name is not None else {})},
        )

    async def fetch_resource(
        self, ref: int | None, limit: int, asker: Asker, name: str | None = None
    ) -> Page:
        """Fetch one checked observed resource; retained status reconciles an unconfirmed reply."""
        return page_from_response(
            await self._post(
                "/browser/fetch-file",
                asker,
                {"ref": ref, "max_bytes": limit, **({"name": name} if name is not None else {})},
            )
        )

    async def dialog_evidence(self, identity: str, asker: Asker) -> dict[str, Any]:
        return await self._post("/browser/dialog-evidence", asker, {"dialog_id": identity})

    async def dialog(self, identity: str, accept: bool, asker: Asker) -> Page:
        return page_from_response(
            await self._post("/browser/dialog", asker, {"dialog_id": identity, "accept": accept})
        )

    async def pixels(self, action: str, body: dict[str, Any], asker: Asker) -> dict[str, Any]:
        """Dispatch only the supported visual operations through the normal task transport."""
        if action not in {
            "observe",
            "crop",
            "pixel-evidence",
            "click-pixel",
            "gesture-evidence",
            "drag-pixel",
        }:
            raise ValueError("Unknown browser pixel operation.")
        return await self._post(f"/browser/{action}", asker, body)
