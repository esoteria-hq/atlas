# The chat hands the user the screen

Status: accepted (2026-11-19). Reverses the Atlas change recorded in
`atlas/harness/subagent_prompt_sources.md` that gave the computerUse Subagent Take over
(`RequestTakeOver`) and its "you can hand them the screen" bullet. Amends
[A computerUse Subagent drives its parent task's browser](2026-10-30-computeruse-drives-its-parents-browser.md)
where they touch: "the Screen its sign-in hands the user" there is now the Screen the chat hands
the user once its Subagent reports the sign-in; that Screen is still the parent task's browser.

When a step on a website needs the user (a password, a code, a captcha Atlas tried and could not
pass, a payment's confirmation), the run that started the work hands them the screen, not the
computerUse Subagent driving the page. The Subagent stops and reports `Status: blocked`, naming the
site, the step and each field's visible label; the chat reads the report, goes through the
sign-in order (a saved login, a password manager, the Secure Form) and, when none of those can do
the step, calls `RequestTakeOver`; the user does the step and presses Hand back, which carries the chat's own turn
on; the chat then dispatches the Subagent again to carry on from that page, resuming it with
`Task` and `resume` when its context helps.

So the hand-over is the chat's:

- Only the chat holds `RequestTakeOver`.
- A computerUse helper can't talk to the user or hand over the screen. If a step needs a human,
  such as a password, 2FA or a payment, it stops and says so clearly in its final report, so the
  chat can take the next step.
- A helper that stopped short or hit a step only the user can do is the chat's cue to follow up or
  hand over the screen, when a Secure Form can't express the step. The chat doesn't ask first: the
  hand-over is the ask. After a hand-back, it dispatches the helper again.

Atlas had done the opposite: the chat could not call `RequestTakeOver` (the tools that drive the
screen were stripped from every run but computerUse), while the skills Atlas bundles told
the chat, line after line, to hand over with Take over. With the chat holding it those lines are
true as written, the chat sees the whole conversation when it asks (the Secure Form first, the
sign-in order, what the user already said), and the sign-in tools that stay with the chat (the
Vault fill, the Secure Form, a sent code) and the hand-over sit in one place.

The screen handed over is still the browser the Subagent drove: a computerUse Subagent drives its
parent task's browser (`docs/adr/2026-10-30-computeruse-drives-its-parents-browser.md`), so the
chat's own Take over shows the page the Subagent stopped on.

## Consequences

- `RequestTakeOver` is no longer a tool that drives the screen (`offered_toolsets.drives_the_screen`).
  It is offered only in the user's own conversation (`RunKind.own_conversation`: the chat, a
  card's or a brief's discussion) and to a login card's own sign-in, which the user's Continue
  started. Compose answers within one press
  (`docs/adr/2026-11-04-compose-works-without-the-cloud-computer.md`), and work nobody watches
  leaves a login card (`docs/adr/2026-10-29-a-run-nobody-watches-leaves-a-login-card.md`), so
  neither holds it; a Subagent's type withholds it with the user-talking tools
  (`subagent_types`).
- The Shell description's CLI login says the same: the user's chat hands over, a Subagent reports
  the step blocked.
- A result that reaches a Subagent no longer tells it to call `RequestTakeOver`: a challenged page
  tells it to report the step blocked (`browser_results._in_the_way`), and a page holding filled
  private fields says either way (`browser_state.FILLED_FIELDS`).
- The machinery for a Subagent waiting on Hand back (its card in the chat, the refusals of
  `MessageSubagent` and `StopSubagent`, a Stop leaving it waiting) stays for a hand-over a profile
  kept from before this change; no new one is made. It can go once none is left.
