"""Bounded UTF-8 RSS/Atom evidence; no entity declarations, XInclude or linked resource reads."""

import hashlib
import re
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree as ET

from cloud_computer.contracts import FeedEntry, FeedPage

ATOM = "{http://www.w3.org/2005/Atom}"


def link(value: str | None, base: str) -> str | None:
    if not value:
        return None
    url = urljoin(base, value)
    parsed = urlsplit(url)
    if (
        len(url) > 2048
        or parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or any(ord(c) < 32 for c in url)
    ):
        return None
    return url


def words(node: ET.Element, name: str, maximum: int = 8000) -> str:
    found = node.find(name)
    return "" if found is None else "".join(found.itertext())[:maximum]


def parse(body: bytes, url: str, observed: str) -> FeedPage:
    text = body.decode("utf-8-sig")
    if (
        "\x00" in text
        or re.search(r"<!\s*(DOCTYPE|ENTITY)", text, re.IGNORECASE)
        or re.search(r"<\?xml[^>]*encoding=[\'\"](?!utf-8[\'\"])[^\'\"]+", text, re.IGNORECASE)
    ):
        raise ValueError("Feeds must be UTF-8 XML without DTD or entity declarations.")
    root = ET.fromstring(text)
    if any(node.tag.startswith("{http://www.w3.org/2001/XInclude}") for node in root.iter()):
        raise ValueError("XInclude is unavailable in public feeds.")
    atom = root.tag == ATOM + "feed"
    channel = root if atom else root.find("channel")
    if channel is None or not atom and root.tag != "rss":
        raise ValueError("The response is not an RSS or Atom feed.")
    nodes = channel.findall(ATOM + "entry" if atom else "item")
    result = FeedPage(
        url=url,
        title=words(channel, ATOM + "title" if atom else "title", 1000),
        observed_at=observed,
    )
    seen: set[str] = set()
    size = 0
    for node in nodes[:100]:
        if atom:
            links = node.findall(ATOM + "link")
            target = next(
                (item.get("href") for item in links if item.get("rel", "alternate") == "alternate"),
                None,
            )
            identity = words(node, ATOM + "id", 2048)
            content = words(node, ATOM + "content") or words(node, ATOM + "summary")
            title = words(node, ATOM + "title", 1000)
            published, updated = (
                words(node, ATOM + "published", 100),
                words(node, ATOM + "updated", 100),
            )
        else:
            target = words(node, "link", 2048)
            identity = words(node, "guid", 2048)
            content = words(node, "{http://purl.org/rss/1.0/modules/content/}encoded") or words(
                node, "description"
            )
            title = words(node, "title", 1000)
            published, updated = words(node, "pubDate", 100), None
        canonical = link(target, url)
        identity = (
            identity
            or canonical
            or "sha256:"
            + hashlib.sha256((title + content + (published or "")).encode()).hexdigest()
        )
        if identity in seen:
            continue
        seen.add(identity)
        size += len(title) + len(content) + len(identity)
        if size > 256000:
            result.truncated = True
            break
        result.entries.append(
            FeedEntry(
                id=identity,
                url=canonical,
                title=title,
                text=content,
                published_at=published or None,
                updated_at=updated or None,
            )
        )
    result.truncated |= len(nodes) > 100
    return result
