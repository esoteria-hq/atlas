"""Sites that stand in the cloud computer's way: Cloudflare's check, a CAPTCHA, or the page itself
refused (403, 429). Atlas tries one `MOST_TRIES` times before the user's Take over
(docs/adr/2026-10-29-captchas-are-attempted-before-take-over.md)."""

import copy
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from cloud_computer.browser_errors import BrowserRefusal
from cloud_computer.contracts import Challenge, ChallengeCounts, ChallengeOutcome, DayCounts

# Input that could get past a challenge: a click, hold or drag ("pointer"), or typing ("keys").
type Attempt = Literal["pointer", "keys"] | None

MOST_TRIES = 2


class TriedEnough(BrowserRefusal):
    status = 409


# Runs in the page and its frames; Cloudflare's check often answers 403, so it comes first.
DETECT = """() => {
  const title = document.title || "";
  const documents = [document];
  for (let i = 0; i < documents.length && documents.length < 64; i++) {
    for (const frame of documents[i].querySelectorAll("iframe")) {
      try { if (frame.contentDocument) documents.push(frame.contentDocument); } catch (_) {}
    }
  }
  const all = (selector) => documents.flatMap((inside) => [...inside.querySelectorAll(selector)]);
  const frames = all("iframe");
  const invisible = (element) => /invisible/i.test(element.getAttribute("data-size") || "")
    || !!element.closest(".grecaptcha-badge");
  const visible = (element) => {
    const options = {opacityProperty: true, visibilityProperty: true};
    if (!element.checkVisibility(options)) return false;
    let view = element.ownerDocument.defaultView;
    while (view && view !== view.parent) {
      try {
        const frame = view.frameElement;
        if (!frame || !frame.checkVisibility(options) || invisible(frame)) return false;
        view = frame.ownerDocument.defaultView;
      } catch (_) { return false; }
    }
    return true;
  };
  const shown = (element) => {
    const view = element.ownerDocument.defaultView;
    const box = element.getBoundingClientRect();
    return visible(element) && box.width >= 20 && box.height >= 20
      && box.bottom + view.scrollY > 0
      && box.right + view.scrollX > 0 && !invisible(element);
  };
  const cloudflare = /just a moment|attention required/i.test(title)
    || all("#challenge-form, #cf-challenge-running, .cf-browser-verification").length > 0
    || frames.some((frame) =>
      (frame.src || "").includes("challenges.cloudflare.com/cdn-cgi/challenge-platform"));
  const widgets = [
    ["reCAPTCHA", ".g-recaptcha", "recaptcha"],
    ["hCaptcha", ".h-captcha", "hcaptcha"],
    ["Turnstile", ".cf-turnstile", "turnstile"],
    ["HUMAN", "#px-captcha", "px-captcha"],
  ];
  const widget = widgets.find(([, selector, source]) =>
    all(selector).some((element) => visible(element) && !invisible(element))
    || frames.some((frame) => (frame.src || "").includes(source)
      && !/[?&]size=invisible/.test(frame.src) && shown(frame)));
  const navigation = performance.getEntriesByType("navigation")[0];
  const status = (navigation && navigation.responseStatus) || 0;
  const host = (location && location.hostname || "").toLowerCase();
  const bodyText = (document.body && document.body.innerText) || "";
  const ddgAnomaly = (host === "duckduckgo.com" || host.endsWith(".duckduckgo.com")) && (
    status === 202
    || all(".anomaly-modal, #anomaly-modal, .anomaly-modal__puzzle").length > 0
    || /bots use duckduckgo|select all squares containing a duck/i.test(bodyText)
  );
  const captcha = widget ? widget[0] : (ddgAnomaly ? "DuckDuckGo" : "");
  return JSON.stringify({ title, cloudflare, captcha, status });
}"""


def challenge_in(found: str) -> Challenge | None:
    seen = json.loads(found)
    if seen.get("cloudflare"):
        return Challenge(kind="cloudflare", detail=str(seen.get("title") or "Cloudflare"))
    if seen.get("captcha"):
        return Challenge(kind="captcha", detail=str(seen["captcha"]))
    if seen.get("status") in (403, 429):
        return Challenge(kind="refused", detail=f"HTTP {seen['status']}")
    return None


_PASSABLE = frozenset({"cloudflare", "captcha"})


def _site(url: str) -> str:
    return (urlsplit(url).hostname or url).lower()


@dataclass
class _Met:
    url: str
    challenge: Challenge
    attempted: bool = False
    handed_over: bool = False
    tries: int = 0


class ChallengeLog:
    """The challenges one browser met, and what came of them, in its `challenges.json`."""

    def __init__(self, data_dir: Path, *, clock: Callable[[], float] = time.time) -> None:
        self._file = data_dir / "challenges.json"
        self._clock = clock
        self._met: _Met | None = None

    def saw(self, url: str, challenge: Challenge | None, *, after: Attempt = None) -> None:
        """A page read at `url` showed `challenge` (or none). Each challenge counts at most once
        per outcome: attempted when read `after` input on it, passed when its site reads clear
        after an attempt and before any Take over."""
        met = self._met
        if after and met and not met.attempted and met.challenge.kind in _PASSABLE:
            met.attempted = True
            self._count(met, "attempted")
        if challenge is None:
            if met and met.attempted and not met.handed_over and _site(url) == _site(met.url):
                self._count(met, "passed")
            self._met = None
            return
        if met and (met.url, met.challenge.kind) == (url, challenge.kind):
            met.tries += after == "pointer"
            return
        self._met = _Met(url, challenge)
        counts = self.counts()
        day = self._day()
        for days in (counts.days, counts.routes.setdefault(challenge.route, {})):
            kinds = days.setdefault(day, {}).setdefault(_site(url), {})
            kinds[challenge.kind] = kinds.get(challenge.kind, 0) + 1
        self._file.write_text(counts.model_dump_json())

    def may_try(self) -> None:
        """Refuse another click, hold or drag on the challenge the page last read showed once
        `MOST_TRIES` of them left it standing (TriedEnough)."""
        met = self._met
        if met and met.challenge.kind in _PASSABLE and met.tries >= MOST_TRIES:
            what = (
                "Cloudflare's check"
                if met.challenge.kind == "cloudflare"
                else f"The CAPTCHA ({met.challenge.detail})"
            )
            raise TriedEnough(
                f"{what} still stands after {met.tries} tries, so Atlas won't try it again: hand "
                "the user the Screen with browser_ask_user (purpose sign-in) and say what it is."
            )

    def handed_over(self) -> None:
        met = self._met
        if met and not met.handed_over and met.challenge.kind in _PASSABLE:
            met.handed_over = True
            self._count(met, "handed_over")

    def counts(self) -> ChallengeCounts:
        try:
            counts = ChallengeCounts.model_validate_json(self._file.read_text())
        except (OSError, ValueError):
            return ChallengeCounts(days={})
        if counts.days and not counts.routes:
            counts.routes = {"cloud": copy.deepcopy(counts.days)}
        return counts

    def _count(self, met: _Met, outcome: ChallengeOutcome) -> None:
        counts = self.counts()
        days = counts.outcomes.setdefault(met.challenge.route, {})
        kinds = days.setdefault(self._day(), {}).setdefault(_site(met.url), {})
        outcomes = kinds.setdefault(met.challenge.kind, {})
        outcomes[outcome] = outcomes.get(outcome, 0) + 1
        self._file.write_text(counts.model_dump_json())

    def _day(self) -> str:
        return datetime.fromtimestamp(self._clock(), UTC).date().isoformat()


def add_counts(into: ChallengeCounts, more: ChallengeCounts) -> None:
    _add(into.days, more.days)
    for route, days in more.routes.items():
        _add(into.routes.setdefault(route, {}), days)
    for route, outcome_days in more.outcomes.items():
        for day, sites in outcome_days.items():
            for site, kinds in sites.items():
                for kind, outcomes in kinds.items():
                    merged = (
                        into.outcomes.setdefault(route, {})
                        .setdefault(day, {})
                        .setdefault(site, {})
                        .setdefault(kind, {})
                    )
                    for outcome, count in outcomes.items():
                        merged[outcome] = merged.get(outcome, 0) + count


def _add(into: DayCounts, days: DayCounts) -> None:
    for day, sites in days.items():
        for site, kinds in sites.items():
            merged = into.setdefault(day, {}).setdefault(site, {})
            for kind, count in kinds.items():
                merged[kind] = merged.get(kind, 0) + count
