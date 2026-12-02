# Browser scripts run through an allow-list

Replaces `docs/adr/2026-10-29-page-scripts-run-with-the-pages-sends-refused.md`.

That decision held page scripts back because the proposed tool ran JavaScript inside the
signed-in page: its callbacks, frames and workers could send after the script returned, past the
interception meant to stop them. Grok Bot's computerUse has a script tool built the other way, and
Atlas now has it: `browser_run_code` runs one async Playwright function, `async (page) => { …;
return value }`, outside the page, and every call it makes on the page passes an allow-list
(`cloud_computer/run_code/worker.mjs`, `cloud_computer/cloud_computer/browser_run_code.py`).

- **No JavaScript the script writes runs in the page.** `evaluate` and its kin, element handles,
  page listeners, routes, cookies and storage, direct HTTP requests, file paths and new contexts
  are refused (`policy_denied`), as Grok Bot refuses them. Nothing of the script outlives the call.
- **Each input is checked as the step tools check theirs.** A click, Enter or Space is checked with
  the cloud computer's own `PRESSES` and `pressed_send` before it happens: one that would press a
  control reading as a send, pay, buy, book or delete is refused, and the Subagent presses that
  one with `browser_click`, where its card is; a click at a point is checked on the element there,
  inside shadow roots, as `browser_click_pixel` finds it. Typing into a sign-in or payment field is
  refused. A filled protected field on the page refuses the script before it starts, one Atlas
  filled from the Vault too: a script's reads (`ariaSnapshot`) print field values.
- **The whole script is checked by Auto Review as it runs**, as every browser action is.
- **The script holds nothing of the process running it.** It runs in a fresh `vm` context whose
  only objects are proxies made inside that context; a locator is the chain of factory calls that
  made it, replayed on the real page when an action crosses the one bridge, as JSON. String code
  generation is off. The worker is a Node process of its own under Node's permission model (its own
  folder to read, a temporary one to write, no child processes or workers), at most 30 seconds and
  256 KB a call, besides its step's usual budget for the checks before it and the page read after
  it. What it logs is kept to its first 200 lines and 64 KB, and an answer too large to read comes
  back as `limit_exceeded`, never as an error of the service.

`browser_fill_form` fills many fields in one call by dispatching each as its own step tool, so it
needs nothing new.

## Considered options

- **Keep page scripts unavailable:** the site playbooks keep their "can't do" steps and repetitive
  pages keep costing dozens of model rounds.
- **Auto Review of the script alone, as Grok Bot's harness relies on:** the review reads code, not
  the page; Atlas keeps its per-press send check too, so a send is held whether or not the review
  saw it coming.
- **In-page JavaScript with send interception (the earlier proposal):** what the replaced decision
  rejected.

## Consequences

- A send inside a script ends it with `policy_denied`; the steps before it already ran. The Subagent
  presses the send with `browser_click`, so its card shows as it does today.
- A script counts as one page on LinkedIn's daily pace, however many pages it opens; Atlas opens
  LinkedIn only when the user asks for it in chat, as before.
- Playwright sets Chrome's download folder when it connects; the cloud computer sets its own back
  after each script (`Transfers.reassert`).
- Not offered in the first version: screenshots, PDFs and uploads inside a script
  (`browser_vision`, `browser_save_pdf`, `browser_upload` do those), other tabs
  (`page.context()`), and Grok Bot's read-only fast path past Auto Review.
- The cloud computer installs `playwright-core` with `npm ci` beside the service
  (`provision.sh`); CI's cloud-computer job runs the worker on Node 24.
