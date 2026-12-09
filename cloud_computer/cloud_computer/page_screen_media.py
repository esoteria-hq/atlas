"""Media playback inspection and controls for Atlas's Chrome pane (`page_screen`)."""

from typing import Any, cast
from urllib.parse import urlsplit

from cloud_computer.page_screen_frames import MediaOp, MediaShown

MEDIA_STATE_JS = """(() => {
  const list = [];
  const walk = (root) => {
    for (const el of root.querySelectorAll('video, audio')) list.push(el);
    for (const el of root.querySelectorAll('*')) {
      if (el.shadowRoot) walk(el.shadowRoot);
    }
  };
  walk(document);
  if (!list.length) return { hasMedia: false, playing: false, muted: false };
  const playing = list.some((el) => !el.paused && !el.ended);
  const muted = list.every((el) => Boolean(el.muted) || el.volume === 0);
  return { hasMedia: true, playing, muted };
})()"""


def media_action_js(action: MediaOp) -> str:
    """JavaScript snippet that toggles mute or playback across the page's media elements."""
    op = "toggle_mute" if action == "toggle_mute" else "toggle_play"
    return f"""(() => {{
  const list = [];
  const walk = (root) => {{
    for (const el of root.querySelectorAll('video, audio')) list.push(el);
    for (const el of root.querySelectorAll('*')) {{
      if (el.shadowRoot) walk(el.shadowRoot);
    }}
  }};
  walk(document);
  if (!list.length) return {{ hasMedia: false, playing: false, muted: false }};
  if ({op!r} === 'toggle_mute') {{
    const allMuted = list.every((el) => Boolean(el.muted) || el.volume === 0);
    for (const el of list) {{
      el.muted = !allMuted;
      if (!el.muted && el.volume === 0) el.volume = 1;
    }}
  }} else {{
    const anyPlaying = list.some((el) => !el.paused && !el.ended);
    if (anyPlaying) {{
      for (const el of list) el.pause();
    }} else {{
      const p = list[0].play();
      if (p && typeof p.catch === 'function') p.catch(() => {{}});
    }}
  }}
  const playing = list.some((el) => !el.paused && !el.ended);
  const muted = list.every((el) => Boolean(el.muted) || el.volume === 0);
  return {{ hasMedia: true, playing, muted }};
}})()"""


def parse_media(value: Any) -> MediaShown:
    if not isinstance(value, dict):
        return MediaShown(False, False, False)
    data = cast(dict[str, Any], value)
    return MediaShown(
        bool(data.get("hasMedia", False)),
        bool(data.get("playing", False)),
        bool(data.get("muted", False)),
    )


def cut_to(text: str, units: int) -> str:
    if len(text.encode("utf-16-le", "surrogatepass")) <= 2 * units:
        return text
    return text.encode("utf-16-le", "surrogatepass")[: 2 * units].decode("utf-16-le", "ignore")


def openable(url: str) -> bool:
    """A web address the bar may open: http or https, with a host and no name or password."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return (
        parts.scheme in ("http", "https")
        and bool(parts.hostname)
        and parts.username is None
        and parts.password is None
    )
