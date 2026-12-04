"""Figma REST reads confined to exact file and node references through fresh tokens."""

import re
from typing import Any, cast
from urllib.parse import parse_qs, urlsplit

from atlas.connections.clients import Clients, Line
from atlas.integrations import figma
from atlas.integrations.errors import ProviderError


def reference(value: str, node: str | None = None) -> tuple[str, str | None]:
    if value.startswith("https://"):
        url = urlsplit(value)
        parts = url.path.split("/")
        if (
            url.hostname not in ("www.figma.com", "figma.com")
            or url.username
            or len(parts) < 3
            or parts[1] not in ("file", "design")
        ):
            raise ProviderError(
                "failed",
                (
                    "Give a Figma Design file link or file key; other file types aren't "
                    "supported here."
                ),
            )
        value = parts[2]
        node = node or parse_qs(url.query).get("node-id", [None])[0]
    if not re.fullmatch(r"[A-Za-z0-9]{1,128}", value):
        raise ProviderError("failed", "Give a valid Figma file key or Design link.")
    if node:
        node = node.replace("-", ":")
        if not re.fullmatch(r"[0-9]+:[0-9]+", node):
            raise ProviderError("failed", "Give a Figma node id such as 1:2.")
    return value, node


def _version_page(key: str, cursor: str) -> dict[str, Any]:
    url = urlsplit(cursor)
    query = parse_qs(url.query, keep_blank_values=True)
    directions = set(query) & {"before", "after"}
    if (
        url.scheme != "https"
        or url.netloc != "api.figma.com"
        or url.path != f"/v1/files/{key}/versions"
        or url.fragment
        or len(directions) != 1
        or set(query) - {"before", "after", "page_size"}
        or any(
            len(values) != 1 or not re.fullmatch(r"[0-9]{1,40}", values[0])
            for values in query.values()
        )
    ):
        raise ProviderError(
            "failed", "Use the next_cursor returned for this exact file's versions."
        )
    direction = next(iter(directions))
    return {"page_size": 50, direction: query[direction][0]}


class Figma:
    async def read(self, line: Line, file: str, node: str | None, depth: int) -> dict[str, Any]:
        key, node = reference(file, node)
        path = f"files/{key}" + ("/nodes" if node else "")
        params: dict[str, Any] = {"depth": depth}
        if node:
            params["ids"] = node
        result = await line.call(
            lambda token: figma.request(line.http, line.presents(token), "GET", path, params=params)
        )
        if node and not result.get("nodes", {}).get(node):
            raise ProviderError(
                "not_found", "Figma returned no accessible node for that selection."
            )
        return {
            **result,
            "url": f"https://www.figma.com/design/{key}"
            + (f"?node-id={node.replace(':', '-')}" if node else ""),
            "note": (
                "Depth is bounded; children beyond it may be omitted. Read a specific "
                "node for more detail. Native authoring is unavailable."
            ),
        }

    async def context(self, line: Line, file: str, kind: str, cursor: str | None) -> dict[str, Any]:
        key, _ = reference(file)
        if kind not in ("comments", "components", "component_sets", "styles", "versions"):
            raise ProviderError(
                "failed", "Choose comments, components, component_sets, styles or versions."
            )
        params: dict[str, Any] = {"page_size": 50} if kind == "versions" else {}
        if cursor:
            if kind != "versions":
                raise ProviderError("failed", "Only version history accepts this cursor.")
            params = _version_page(key, cursor)
        result = await line.call(
            lambda token: figma.request(
                line.http, line.presents(token), "GET", f"files/{key}/{kind}", params=params
            )
        )
        if kind == "versions":
            following = result.get("pagination", {}).get("next_page")
            if following:
                if not isinstance(following, str):
                    raise ProviderError("failed", "Figma returned an invalid version page.")
                _version_page(key, following)
            result = {**result, "more": bool(following), "next_cursor": following or None}
        return {
            **result,
            "url": f"https://www.figma.com/design/{key}",
            "note": (
                "Published library metadata only; Variables API and native editing aren't included."
            ),
        }

    async def comment(self, line: Line, file: str, body: dict[str, Any]) -> dict[str, Any]:
        key, node = reference(file, body.get("client_meta", {}).get("node_id"))
        if node:
            await self.read(line, key, node, 1)
        comments = await self.context(line, key, "comments", None)
        parent = body.get("comment_id")
        if parent and not any(
            item.get("id") == parent and not item.get("parent_id")
            for item in comments.get("comments", [])
        ):
            raise ProviderError(
                "not_found", "Choose a root comment from this exact Figma file before replying."
            )
        result = await line.call(
            lambda token: figma.request(
                line.http, line.presents(token), "POST", f"files/{key}/comments", body=body
            )
        )
        if not result.get("id"):
            raise ProviderError(
                "failed", "Couldn't confirm the comment. Check Figma before retrying."
            )
        return result

    async def export(
        self, line: Line, file: str, node: str, format: str, image_ref: str | None, most_bytes: int
    ) -> tuple[bytes, str, dict[str, Any]]:
        key, selected = reference(file, node)
        if not selected:
            raise ProviderError("failed", "Select one exact node to export.")
        if image_ref:
            design = await self.read(line, key, selected, 5)
            if not contains_image(design, image_ref):
                raise ProviderError(
                    "not_allowed", "That image fill wasn't returned for the selected node."
                )
            answer = await line.call(
                lambda token: figma.request(
                    line.http, line.presents(token), "GET", f"files/{key}/images"
                )
            )
            url = answer.get("meta", {}).get("images", {}).get(image_ref)
        else:
            if format not in ("png", "jpg", "svg", "pdf"):
                raise ProviderError("failed", "Choose PNG, JPG, SVG or PDF.")
            answer = await line.call(
                lambda token: figma.request(
                    line.http,
                    line.presents(token),
                    "GET",
                    f"images/{key}",
                    params={"ids": selected, "format": format, "scale": 1},
                )
            )
            url = answer.get("images", {}).get(selected)
        if not isinstance(url, str) or not url:
            raise ProviderError(
                "not_found", "Figma couldn't export the selected node or image fill."
            )
        content, media_type = await line.call(
            lambda token: figma.download(line.http, url, most_bytes)
        )
        if image_ref:
            suffix = {
                "image/png": "png",
                "image/jpeg": "jpg",
                "image/webp": "webp",
                "image/gif": "gif",
            }.get(media_type)
            if suffix is None:
                raise ProviderError(
                    "not_allowed", "Figma returned an unsupported original image type."
                )
        else:
            suffix = format
        return (
            content,
            suffix,
            {
                "file_key": key,
                "node": selected,
                "image_ref": image_ref,
                "url": f"https://www.figma.com/design/{key}?node-id={selected.replace(':', '-')}",
            },
        )


def contains_image(value: object, image_ref: str) -> bool:
    if isinstance(value, dict):
        return cast(dict[str, Any], value).get("imageRef") == image_ref or any(
            contains_image(item, image_ref) for item in cast(dict[str, Any], value).values()
        )
    return isinstance(value, list) and any(
        contains_image(item, image_ref) for item in cast(list[object], value)
    )


CLIENTS = Clients(products={"figma": "Figma"}, figma=Figma())
