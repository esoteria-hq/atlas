# Atlas phone coverage

[Open the six galleries or the searchable prototype](README.md). Each platform has
621 screen examples across 207 boards. A board number is the same in every gallery.
The numbers exclude the angled cover, Home studies and additional scroll positions.

## Page registry

The first column follows [the renderer registry](../../src/renderer/lib/nav-places.ts).
Use a hash in the preview URL or type the ID into the design directory below the phone.

| Renderer section | Phone starting point | Additional boards                       |
| ---------------- | -------------------- | --------------------------------------- |
| home             | #home                | 030 to 037, 056 to 057                  |
| approvals        | #needs               | 002 to 003, 028 to 029, 038 to 055, 058 |
| work             | #work                | 194, 199 to 200                         |
| sales            | #sales               | 191 to 194                              |
| marketing        | #marketing           | 195                                     |
| finance          | #finance             | 196 to 197                              |
| operations       | #ops                 | 198                                     |
| make             | #make                | 162 to 170                              |
| calendar         | #calendar            | 064 to 070                              |
| rolodex          | #people              | 074 to 079                              |
| routines         | #routines            | 063, 097 to 103                         |
| trail            | #activity            | 087 to 088                              |
| connectors       | #connectors          | 104 to 110                              |
| settings         | #settings            | 019 to 023, 119 to 161                  |
| documents        | #documents           | 083 to 086, 089, 180 to 184             |
| memory           | #memory              | 090 to 096                              |
| session          | #chats, #chat        | 004 to 006, 059 to 062, 171 to 190      |
| meeting          | #meeting             | 011, 065 to 067, 071 to 073             |
| person           | #person              | 013 to 015, 074 to 079                  |
| company          | #company             | 080                                     |
| deal             | #deal                | 059, 081                                |
| topic            | #topic               | 082                                     |
| onboarding       | #welcome             | 024, 122                                |
| grants           | #grants              | 025, 123 to 126                         |
| signedOut        | #signedout           | 024, 119                                |
| plan             | #plan                | 025, 140 to 141                         |
| settingUpHere    | #setup, #ai          | 024 to 026, 121, 127 to 138             |
| connectElsewhere | #connect             | 025, 120                                |

- [Setup and all 17 Settings tabs](setup-coverage.md) includes provider choices, sign-in, permissions, plan changes and recovery.
- [Meetings, records, apps and routines](records-coverage.md) includes loading, empty and unavailable examples on boards 111 to 118.
- [Work, Make, files, chat and computers](work-coverage.md) covers the other panes that open from a page.

## Decisions

These examples follow the [23 approval kinds](../../src/renderer/app/approvals/card-faces.tsx).
The queue and draft actions use full-width details. The final action stays in the dock
while the user scrolls. A request exposes its scope and a payment exposes the amount.

| Kind                 | Preview                         |
| -------------------- | ------------------------------- |
| auto_review.action   | #policy                         |
| mac_app.use          | #mac-app                        |
| screen_control.lease | #lease, #controlling            |
| email.send           | #review, #edit, #undo, #receipt |
| calendar.change      | #invite                         |
| slack.send           | #post, #post-edit               |
| notes.append         | #note-add, #note-edit           |
| imessage.send        | #text, #text-edit               |
| browser.send         | #browser-send                   |
| crm.change           | #crm-update                     |
| google.request       | #google-call                    |
| microsoft.request    | #microsoft-call                 |
| tool.action          | #tool-action                    |
| tool.request         | #tool-request                   |
| rule.change          | #rule-change                    |
| skill.save           | #save-skill                     |
| lessons.offer        | #lesson                         |
| credits.app_action   | #app-cost                       |
| credits.spend        | #spend, #over                   |
| instantly.send       | #launch                         |
| app.launch           | #app-launch                     |
| finance.write        | #finance-write                  |
| finance.buy          | #buy, #pay-choice, #wallet      |

Review groups and exceptions via #batch, #partial, #revised, #delivery, #stale,
#private-form, #fill-unknown and #stuck. The live five-second timer belongs to
#undo in single-screen mode. Boards freeze the queue for inspection.

## Capsule examples

| Board | Try it                                                                           |
| ----- | -------------------------------------------------------------------------------- |
| 201   | Compare Above, Inside and Below with the same queue and draft.                   |
| 202   | Review the live card, defer a request, and inspect a sample decision.            |
| 203   | Edit the second email independently. Check the recipient, Undo and receipt.      |
| 204   | Answer a chat question by voice, check the text and retry after an interruption. |
| 205   | Choose a region. Pause, minimize and return from a different tab.                |
| 206   | Review computer control or open a private form from a task.                      |
| 207   | Review a meeting offer and pause or resume the timer.                            |

The phone draws on the desktop [queue controls](../../src/renderer/app/needs/NeedsToolbar.tsx),
[approval bar](../../src/renderer/app/needs/NeedsReadyBar.tsx) and [capsule sheet](../../src/renderer/app/capsule/ComposeViews.tsx).
The queue control sits above the live card. The arrows change cards independently of
the fold button. Folding an email hides Send. During the countdown, Undo stays in
the bottom dock. Payment requires a separate confirmation.

## Presence and brand

The preview uses the existing Seam lockups, Atlas icons, Satoshi release font switch
and [orb engine](orb.tsx). The light screens use neutral paper, ink numerals and
7 px Grow or Save dots. Each color pill uses an 8% fill and a 28% outline.
The angled cover uses the 2 to 1 Seam. The darker palettes use light numerals.
Small orbs below 64 px hold still. The phone uses the engine’s 110-dot geometry
at both sizes. Chat and task status capsules show the orb beside the label. Orbs on dark surfaces use the monochrome idle state
without a book color. Text and controls continue to show the current state.

| Orb state on paper | Example             |
| ------------------ | ------------------- |
| Idle               | #home, #voice-start |
| Listening          | #voice              |
| Thinking           | #thinking           |
| Speaking           | #speaking           |
| Working            | #running            |
| Held               | #voice-retry        |
| Recording          | #live               |
| Alerting           | #wake, #grow, #save |
| Muted              | #muted              |
| Overnight          | #overnight          |
| Verifying          | #verifying          |
| Undo               | #grace              |
| Done               | #confirmed          |

## Scope of the review

The phone keeps in-progress work in a compact status control. A view beside a desktop
chat opens at full width with a return to the conversation. Local shortcuts, audio
sources and Mac permissions stay attached to the computer that owns them.

Examples illustrate distinct states. Repeated providers, every server message, every
filter combination and every time-dependent variation share layouts. Some screens
are available only from the directory. Inputs and button states outside the selected
walkthroughs are illustrative. No live service or native permission is exercised.
The browser frames model portrait dimensions. Hardware, OS dialogs, keyboard behavior,
real recordings and live transactions need separate native testing.
