"""Conference URLs supplied in a calendar invitation's location or agenda."""

import re
from html import unescape
from urllib.parse import urlsplit


def conference_link(*texts: str) -> str | None:
    for text in texts:
        for match in re.finditer(r"https://[^\s<>\"']+", unescape(text)):
            link = match.group(0).rstrip(".,;)]}")
            try:
                url = urlsplit(link)
                host = url.hostname or ""
                if url.username or url.password:
                    continue
            except ValueError:
                continue
            if host in ("meet.google.com", "teams.microsoft.com", "teams.live.com") or any(
                host == domain or host.endswith("." + domain)
                for domain in ("zoom.us", "webex.com", "whereby.com")
            ):
                return link
    return None
