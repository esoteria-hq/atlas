"""Sites that stand in the cloud computer's way: Cloudflare's check, a CAPTCHA, or the page itself
refused (403, 429). Each page read is checked in the page (`DETECT`); one that lands on a
challenge is reported with the page and counted per site per day in the data folder's
`challenges.json` and by the route it was met on, so admins can see which sites need the
user's own connection (the Mac route) or a residential address. Reading the same challenged
page again doesn't count it twice. Atlas tries a challenge itself, but after `MOST_TRIES` clicks,
holds or drags it still stands, another is refused and the run is told to hand the user the
Screen (docs/adr/2026-10-29-captchas-are-attempted-before-take-over.md).
"""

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

# Input that could get past a challenge: a click, hold or drag ("pointer"), or typing ("keys",
# which a page with a challenge widget beside its form takes for other reasons too).
type Attempt = Literal["pointer", "keys"] | None

# How many clicks, holds or drags on a challenge that still stands Atlas makes before it hands the
# user the Screen: a real try and one more, never a loop.
MOST_TRIES = 2


class TriedEnough(BrowserRefusal):
    status = 409


# Run in the page: what of a challenge it shows, in the page and every frame it can read.
# Cloudflare's own check page first (it often answers 403 too), then a CAPTCHA widget (HUMAN's
# is its Press & Hold button), then the page's own status. A widget counts only when the user
# would see it: invisible ones (score-only reCAPTCHA, its corner badge, the frames ad networks
# load on news sites) ask nothing of anyone.
# A frame it can't read (another site's) is judged by where it comes from and whether it shows.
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
  const captcha = widget ? widget[0] : "";
  const navigation = performance.getEntriesByType("navigation")[0];
  const status = (navigation && navigation.responseStatus) || 0;
  return JSON.stringify({ title, cloudflare, captcha, status });
}"""


def challenge_in(found: str) -> Challenge | None:
    """The challenge `DETECT`'s answer shows, if any."""
    seen = json.loads(found)
    if seen.get("cloudflare"):
        return Challenge(kind="cloudflare", detail=str(seen.get("title") or "Cloudflare"))
    if seen.get("captcha"):
        return Challenge(kind="captcha", detail=str(seen["captcha"]))
    if seen.get("status") in (403, 429):
        return Challenge(kind="refused", detail=f"HTTP {seen['status']}")
    return None


# A person is asked to pass these, so Atlas tries them before handing the user the Screen; a
# refused page asks nothing anyone could try.
_PASSABLE = frozenset({"cloudflare", "captcha"})


def _site(url: str) -> str:
    return (urlsplit(url).hostname or url).lower()


@dataclass
class _Met:
    """The challenge the page last read showed, and what has come of it so far."""

    url: str
    challenge: Challenge
    attempted: bool = False
    handed_over: bool = False
    # Clicks, holds and drags after which the page still showed it.
    tries: int = 0


class ChallengeLog:
    """The challenges met by one browser, and what came of them, in its data folder's
    `challenges.json`."""

    def __init__(self, data_dir: Path, *, clock: Callable[[], float] = time.time) -> None:
        self._file = data_dir / "challenges.json"
        self._clock = clock
        self._met: _Met | None = None

    def saw(self, url: str, challenge: Challenge | None, *, after: Attempt = None) -> None:
        """A page read at `url` showed `challenge` (or none), counted on the route it was seen
        on unless it is the same challenged page read again. Read `after` input Atlas made on a
        challenge a person is asked to pass, that input counts it attempted; read clear on the
        same site after an attempt, and before any Take over, it counts as passed. Each
        challenge counts at most once per outcome, however many tries it took; a pointer try
        after which it still stands counts towards `MOST_TRIES` (`may_try`)."""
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
        """The user took over the Screen: a challenge a person is asked to pass, on the page
        last read, counts as handed over to them."""
        met = self._met
        if met and not met.handed_over and met.challenge.kind in _PASSABLE:
            met.handed_over = True
            self._count(met, "handed_over")

    def counts(self) -> ChallengeCounts:
        """Counted before challenges had routes, they were all met on the Cloud route."""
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
    """Add `more`'s counts to `into`'s, as every browser's are read together."""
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
