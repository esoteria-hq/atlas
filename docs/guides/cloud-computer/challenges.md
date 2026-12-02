# Challenges

CAPTCHA widgets and Cloudflare checks: which count, `/challenges` counts and outcomes by route, and the tries before Take over. Moved from `cloud_computer/AGENTS.md`.

- `challenges.py` reports CAPTCHA widgets (HUMAN's Press & Hold among them) only when Chrome
  considers them visible, including
  opacity and CSS visibility through same-origin frame ancestors. Invisible-score widgets,
  badges and undersized/off-page CAPTCHA frames remain excluded. Each challenge names, and is
  counted with, the route the proxy used as the page was read (`Challenge.route`): `/challenges` answers `days` (every route) and
  `routes` (by route); counts saved before routes existed read as the Cloud route's.
  `outcomes` (by route, day, site and kind) says what came of the Cloudflare checks and CAPTCHAs
  met: `attempted` when a page read follows Atlas's click, hold, drag, typing or key press on
  one, `passed` when a later read on the same site is clear after an attempt and before any
  Take over, `handed_over` when Take over starts on it; each at most once per challenge.
  Atlas tries a challenge before the user is handed it, but at most `MOST_TRIES` (2) clicks, holds
  or drags that leave the same challenged page standing: the next is refused (409, `TriedEnough`,
  `ChallengeLog.may_try`) with words telling the run to hand the user the Screen; typing and keys
  don't count, as a form beside a challenge widget takes them for other reasons
  (`docs/adr/2026-10-29-captchas-are-attempted-before-take-over.md`).
