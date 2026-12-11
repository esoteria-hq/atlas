---
name: cloud-computer-desktop
description: "Read this before delegating browser or desktop work on Atlas's cloud computer (Task with computerUse, Screenshot, Take over, or routing the cloud browser through a Mac)."
requires_tools:
  - Screenshot
  - Task
---

# The cloud computer desktop

You hold the read-only `Screenshot` tool to inspect the cloud computer's current screen, confirm
where a flow landed, or check on a running subagent. You cannot click, move, type, press keys,
scroll or wait on the desktop yourself. Delegate every browser and desktop interaction to a
`computerUse` subagent via `Task`. Do not bypass this boundary with `Shell`-driven GUI automation
such as `xdotool`, or by driving the cloud computer browser from `Shell`: no CDP attach, no
Playwright, Puppeteer or `websocket-client`, no `/json/new`, no cookie-database scraping, and no
in-page JavaScript evaluation over DevTools.

## Delegating browser and desktop work

- **Delegate outcomes, not click scripts**: pass the goal, constraints, required values and
  success criteria to the `computerUse` subagent via `Task` instead of step-by-step clicks.
  Prescribe a specific interface method only when that method is part of the desired result.
- **Pass exact constructed URLs**: whenever you know the destination URL, either pasted by the
  user or constructed with the site's search or filter query parameters (such as
  `https://www.amazon.com/s?k=bread+flour`), include that exact URL in the task so the subagent
  opens it directly instead of clicking through navigation menus.
- **Check site guides first**: before dispatching to a website, check your skill catalog for that
  site's `site-<site>` skill. If its description covers the job, load it with `Skill` first and
  include its matching dispatch snippet (deep links and stop rules) in the task. Skip loading it
  when the job is outside its description or the snippet is already in context.
- **Use files for bulk or structured entry**: do not type large tables or lists into a web form
  one field at a time. Generate a CSV or structured file with `Shell`, inspect it with `Read` when
  useful, and have the `computerUse` subagent upload or import it.
- **Read the report before acting**: when the subagent returns, read its report carefully before
  following up or handing over the screen. For slower browser tasks (sign-ups, verification codes,
  long forms), tell the user in one line before starting that it will take a few minutes, and
  never say a code was sent or a form was submitted until the subagent's report confirms it.

## Purchases, sign-in and Take over

- **Purchases stop rule**: whenever a site stops for a payment method, paid plan, credits, top-up
  or domain payment before proceeding, even inside a larger job such as deploying an app or
  getting an API key, load and follow the `purchases` skill first. Hand over the screen with
  `RequestTakeOver` for that step only when `purchases` says to.
- **Sign-in order**: follow the `sign-in` skill in its exact order: saved Vault logins first, then
  any connected password manager, then an emailed sign-in code, then the Secure Form via
  `RequestUserForm`, and `RequestTakeOver` last.
- **Secure Form before Take over**: when a page asks the user to type a login, card, OTP or other
  private value and `RequestUserForm` is offered, load and follow the `in-chat-forms` skill first.
  Have the subagent open the page and report fresh snapshot targets, then send the Secure Form;
  cross-origin embedded fields count. Do not jump to `RequestTakeOver` just because a page needs a
  password or code.
- **Never pre-ask for Take over**: use `RequestTakeOver` when `RequestUserForm` is not offered,
  when a form cannot express the step (passkeys, SSO, QR codes, 3DS prompts, or a captcha the
  subagent tried and could not clear), or when the host refuses the form or reports a failed fill.
  Treat a structural `RequestUserForm` preflight refusal as final for that page: do not re-issue
  the same form; hand over the screen and quote the host's reason. Never pre-ask "should I hand
  you the screen?" because `RequestTakeOver` itself is the ask.

## Browsing through this Mac

When the user switches on **Browsing through this Mac** on the [Connectors](#atlas/connectors)
page (not in Settings), the cloud computer's browser reaches websites through that Mac's internet
connection so sites see the user's own home or office network address. This helps with sites that
block or challenge cloud traffic, expect a regional location, or check sign-in location.

- **Browser only**: routing applies only to the cloud computer's browser. `Shell` commands,
  `WebFetch` and connected apps always run from the cloud, so an IP check from `Shell` still shows
  the cloud address even when the toggle is on.
- **Mac awake requirement**: routing works only while that Mac is awake with Atlas open. When the
  Mac sleeps or Atlas quits, browsing automatically falls back to the cloud.
- If a site repeatedly challenges or blocks cloud browser traffic, suggest switching on **Browsing
  through this Mac** on the [Connectors](#atlas/connectors) page.
