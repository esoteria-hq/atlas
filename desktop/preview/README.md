# The browser preview

The whole main window in a browser, over a sample world, for design rounds and reviews. It is the
real renderer (`src/renderer`) with the renderer tests' fake engine (`tests/renderer/fake-engine.ts`)
behind its socket and their fake `window.atlas` (`tests/renderer/fake-bridge.ts`). Nothing here is
in the packaged app: electron-builder packs `out/` only.

```sh
cd desktop
bun run preview                       # opens http://127.0.0.1:5180
PREVIEW_PORT=5199 bun run preview     # another port, without opening a browser
bun run preview:build                 # builds it once (scripts/check desktop runs this)
```

## The world

Dana Whitfield sells for Northwind. What the engine serves comes from the fake engine, seeded by
`world.ts`: the Rolodex week the tests use (Priya at Acme with her Gmail merged in, Elena at
Contoso, Nina within reach, a LinkedIn connections file handed in seven weeks ago), Google, Microsoft, Slack, HubSpot, Apollo and Instantly connected, a card of
every kind waiting for her yes (`world-cards.ts`, both ways a purchase is paid), every Atlas card
from her routines and from Atlas's own work (`world-work.ts`: results with a file, an app item, an
estimate and the morning brief, questions, stuck cards with each fix (Try again, Apply, Connect,
Take over), a routine change, the approval cards a routine and Atlas prepared, and two cards she
dismissed that What Atlas did can bring back), the month's tally Home's month line and What Atlas did's doors read
(what went out this month in Grow and Save, a deal in euros on its own, and the answers), and the
chats (`world-chats.ts`): a territory research run as a durable
task with steps, to-dos, subagents (one asking her), files it made and a file on her Mac; a chat
where Atlas asks her a question; one that used the cloud computer; one whose cards were sent (Open in Slack,
Open in Gmail), failed and set aside until the morning; one where Atlas asks her to connect
Salesforce (its Connect card, "Contoso opportunities"); a call the engine recorded and wrote up an hour ago, "Acme renewal: pricing"
(`world-meetings.ts`), whose Ask Atlas to do it, Tell Atlas, thumbs, speaker rename, Rewrite the
write-up and Undo go through the engine's `write_up` methods; and What Atlas did
(`world-trail.ts`, agreeing with the month's tally: what went out with its worth and receipt, two
rows not yet seen, the month's 14 answers, a routine's run, inbox reads, what Atlas learned, the
briefs and a file it made). The rest (meetings
before and after, briefs and write-ups, routines, What Atlas knows, Documents, Settings) is the
sample data `bun run dev` shows (`src/renderer/api/
sample*.ts`), with Find a time's guests and every card's worth added in `sources.ts`.

The fake engine acts on its own (`engine-acts.ts`): a message gets a canned streamed answer, and an
approved card goes out a moment later. In the browser's console, `engine` is the fake engine:
`engine.cards`, `engine.waiting(card)`, `engine.rolodexPages`. `say("send it")` plays a Compose press
over Atlas's window (the bridge's `compose.onHeard`) and resolves with what the window answers it
did: the fake engine reads "approve", "send it", "yes", "not now", "next" and "show me the next
one" itself (`tests/renderer/fake-reader.ts`), and other words as
`engine.reader.reads("make it shorter", { verb: "revise", words: "make it shorter" })` says; the
lit card on screen hears it, as in the app. The text to Acme carries the user's own figure ("You
said"); saying a figure over a card ("it's worth 30k") sets one, through the fake engine's
`approval.value`. A `revise`, or the lit card's "Make it shorter" or "Change it",
goes through the fake engine's `approval.revise` (`tests/renderer/fake-revisions.ts`): words get
shorter (a count halves), an invite moves to a weekday the change names ("say Friday instead"),
and Undo puts the card back.

## Scenes

`?scene=` opens a moment other than the everyday app (`scenes.ts`): `onboarding`, `back-in` (a
permission lost), `signed-out`, `plan-ended`, `plan-none`, `plan-full` and `plan-building` (the Account's Plan
stops Atlas), `offline`, `update-ready`, `update-required`, `health` (a
connection needs reconnecting), `empty` (nothing waits for her yes), and the capsule's window
in place of the main window: `capsule` (a Compose press drafted an email: Send and Not now in
the sheet, main's part played by `capsule.tsx`), `capsule-click-only` (Open in Approvals) and
`capsule-working` (a press at work: one step line as its steps come in), and a meeting's
questions: `capsule-meeting-call` (a call holds the mic: Record audio), `capsule-meeting-soon` (a
meeting about to start: when, where, who, Open brief, Join & record) and
`capsule-meeting-check-in` (two hours in: Still in the meeting? in the capsule itself).

## When the app changes

A page whose data the engine starts serving reads it from the fake engine here too: seed it in
`world.ts`. A new card kind fails `tests/renderer/preview-world.test.tsx` until `world-cards.ts`
has one.
