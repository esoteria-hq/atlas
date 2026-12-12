# Atlas on a phone

This portrait prototype covers 621 screens and states in 207 groups. It uses Atlas’s font, orb,
icons and buttons with sample data. It runs separately from the desktop and web apps.

## Browse the designs

| Phone   | Light                             | Dark                            | Obsidian                                |
| ------- | --------------------------------- | ------------------------------- | --------------------------------------- |
| iPhone  | [Light](gallery/iphone-light.md)  | [Dark](gallery/iphone-dark.md)  | [Obsidian](gallery/iphone-obsidian.md)  |
| Android | [Light](gallery/android-light.md) | [Dark](gallery/android-dark.md) | [Obsidian](gallery/android-obsidian.md) |

[Coverage and exceptions](coverage.md) maps the designs to Atlas. The galleries include
both ends of long lists and compare three Home layouts. System follows the device’s
light or dark preference. Obsidian has its own black surfaces.

## Open the interactive prototype

From the repository root, run `PREVIEW_PORT=5180 bun run --cwd desktop preview`.
Open [the phone preview](http://127.0.0.1:5180/preview/mobile-prototype/index.html).
On a desktop browser the controls below the phone switch platform, theme and screen.
On a narrow viewport the preview uses the whole window. Browser Back retraces your steps.

Use the magnifying glass **below the phone** to search designs by name, group
or screen ID. On a narrow display open [review mode](http://127.0.0.1:5180/preview/mobile-prototype/index.html?review)
for that control. The search inside Atlas is part of the design.

## Capsules and cards

Start with [the placement study](gallery/iphone-light.md#capsules-and-cards).
Choose Above, Inside or Below in the layout selector on Home or Needs you. To open
one directly, use `?variant=Above#needs`. The prototype defaults to Above. It keeps
the status before the card and the decision below it. Inside adds another row to
the card. Below moves the controls as you switch between short and long requests.

- Tap the capsule to fold or reopen its card. The arrows move through the six requests.
  Not now opens a reminder. Pick a time, open Set aside and undo the reminder.
- In Chats, open Q4 territory research. Choose a region or tap the mic to try the
  sample spoken answer. Pause, minimize, switch to Work and reopen the same task.
  Chat and task status capsules show the Atlas orb beside the status text.
- From the Needs you menu, try the deal comparison or the meeting timer.
  Pausing freezes the sample timer. Stop remains available when the card is folded.
- Search for `spend` to change the credit estimate or `buy` to inspect the payment
  confirmation. These are sample interactions. They do not use real services.

## Try it

- Open Needs you, pick the two emails, edit the first and review it. Send offers Undo for five seconds before the sample receipt.
- Open Chats and Q4 territory research. Follow the file or task, or start a chat with the pen.
  Type to switch the microphone to Send. The plus opens the attachment picker.
- Open More, Calendar, then Bennett renewal. Move between Brief, Write-up and Transcript.
- Open More, Settings, Account and change appearance. The new palette applies across screens.
- Search the design directory for `Spoken decisions`, `Vault`, `cfg-keys` or `view-card`.

The screen picker includes alternate points in time, such as a paused task and its result.
Controls illustrate placement. Only selected paths respond. Nothing connects to an account,
records audio, moves money or sends a message. Draft text lasts only until reload.

## Design choices

Home compares three layouts. Tabs keeps the next meeting and first decision visible.
Menu makes more space for updates but hides the other destinations. Focus keeps the
composer close and drops the day summary. The draft uses Tabs.

A detail replaces the list so a draft, record or transcript can use the full width.
Decisions stay below the scrolling content. The badge counts blockers, while All counts
the whole queue. Phone permissions live with the device. Mac shortcuts, updates and local
access stay on the Mac.

For three screens side by side, use the screen group name in the query, for example
[Conversations on iPhone](http://127.0.0.1:5180/preview/mobile-prototype/index.html?board=Conversations)
or [Conversations on Android](http://127.0.0.1:5180/preview/mobile-prototype/index.html?board=Conversations&device=android).
Use a wide browser window. The status area, gesture bar and frame are drawn for comparison.

For a specific group, use its first screen ID with `?gallery&theme=obsidian#voice-start`.
Change the hash to jump to another group. Use `?board=layouts` for the Home studies
or `?board=cover` for the angled overview.

The boards use the release font. Set `ATLAS_SATOSHI_FONTS_DIR` to a local folder
containing `satoshi-400.woff2`, `satoshi-500.woff2` and `satoshi-700.woff2` before
starting the preview to reproduce the typography. The open-source checkout defaults to
Hanken Grotesk. Keep the release font files out of the repository.
