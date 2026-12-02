# Info cards show by id

Amends [Words about a card need a card](2026-11-07-words-about-a-card-need-a-card.md), which had
rejected a `cards` field on SendToUser. No ADR recorded `ShowInfoCards`' design; it came from
`.scratch/card-parity/issues/15-headline-product-shipment.md`.

Atlas showed what it found with `ShowInfoCards`, where the model typed each card's whole content:
title, source, link, date and why it matters. The card was the model's words, so it could get
any of them wrong, and nothing kept the reply from repeating the card.

Grok Bot does it the other way round (`~/code/grok-re/system-prompt/cards/CARD-TYPES.md:154-175`).
The tool that found something builds the card from its own data and registers it under a
five-character id (`registerRenderCard`, `render-card-registry.ts`). Its result tells the model:
`To show it, list "AB12C" in SendToUser cards; it appears after your text…`. `SendToUser` takes
`cards: [ids]` and refuses a send that lists more than 5, an id no tool gave this turn, or a card
already shown this turn. It also refuses content that restates a listed card: one of its
fallback lines, its link, a list line naming it, or three or more of the cards' names
(`resolveRenderCards`, `RENDER_CARDS_RESTATED_ERROR`,
`~/code/grok-re/system-prompt/source-ce1748b/grok-bot-harness/src/runner/tools/send-message-tool.ts:298-326,512-519`).
The harness then writes the message as the lead sentence, a blank line and each card's fallback
text, with the cards attached (`renderCardMessageBody`).

Atlas now does the same for headlines:

- **The tools that find stories register their cards.** `SearchHackerNews`,
  `ListHackerNewsStories`, `SearchReddit`, `ListSubredditPosts` and `ReadFeed` give each story a
  headline card: its title, its source (Hacker News, r/sales, the feed's name), the page it came
  from and when it was published. Each item in the result carries its card's id (`card`), and the
  result says how to show it (`info_card_ids.NEXT_STEP`). Cards are given only to a run that talks
  to the user through `SendToUser`. A Subagent or a routine's run gets none. The ids are kept in
  `info_card_ids` (`atlas/store/info_card_ids.py`), not in the result. Grok Bot keeps the card in
  the stored result and sends the model only its text; Atlas sends the model the whole result,
  and the chat must show the cards again when it is reopened.
- **SendToUser lists them.** `cards` takes at most 5 ids. An id no call gave in the time an id
  lasts (below), a card already shown, or a lead that restates a card is refused with Grok Bot's
  words, and nothing is sent (`atlas/tools/info_card_ids.py`). A send that lists cards skips the word check of the ADR
  this amends, because it does show cards.
- **The message is written with its cards.** Its words become its lead, a blank line, then each
  card's line, `- [Title](link) · Source` (`sent_message.with_cards`). `message.sent` and the
  stored message carry `cards_at`, where those lines start. The chat shows the lead and the cards
  (`info_cards.shown`, an `info_cards` part keyed by the SendToUser call). Anything that reads the
  words alone, such as Compose's answer, reads the lines.
- **`why` is gone from new headlines.** A tool can't know why a story matters to the user, so the
  lead sentence says it. The wire keeps `why` for older chats' cards.

## How long an id lasts

First an id lasted the turn it was given in, as most of Grok Bot's do. Verify run
2026-11-07-13-58-51-78826 (case 7) showed what that costs: asked for the top Hacker News stories
about AI agents, the chat searched, handed the ranking to a Subagent, and answered when the
Subagent reported, about 3.5 minutes later, with a list in its words and no cards.

Grok Bot keeps some ids past their turn: "Ids last one turn. Flight cards are restored for 12
turns (`FLIGHT_CARD_RESTORE_MAX_TURNS`); weather cards are restored on a resumed turn
(`turn-render-cards.ts`, E:670916)" (`~/code/grok-re/system-prompt/cards/CARD-TYPES.md:165`).
In its code a card restored from the turn being resumed can be listed by id, and the flight
cards of the last 12 turns are found again by the flight tools (`createTurnRenderCardRegistry`,
`lookup`, `findLatest`,
`~/code/grok-re/static/sand-host/x-ce1748b/sand-host/sand-eval-runner.cjs:586672-586684,670916-670958`).

Atlas now does both for every headline card, by id: an id lasts its own turn, including that
turn resumed when a Subagent reports (no message of the user's comes between), and the chat's
next 12 turns (`info_card_ids.RESTORE_TURNS`). A turn is counted by the user's messages after
the message that made the call; an id whose call an edit took back is gone. A card still shows
once: one shown on an earlier turn is refused like one shown on this turn. The result's next
step says the ids last into later turns. This goes further than Grok Bot, where only the resumed
turn's restored ids are listed by id, because a user asking "show me that one" a few messages on
should get the card, not the link in words, and Atlas already keeps every registered card in the
store.

Products and shipments keep `ShowInfoCards`. No Atlas tool produces their data: there is no
product search, and a tracking page is read with WebFetch or the browser like any other page.
Grok Bot doesn't show these by id either. Its products and shipments are fields the model fills
on `SendToUser` itself (`shopping`, `shipment`; CARD-TYPES.md:55-56, `send-message-tool.ts:325-511`).
So the smallest honest step is to leave both kinds where they are. `ShowInfoCards` now refuses a
headline and points to the id. An older chat's headlines are still read back from its stored
calls. If products and shipments should follow Grok Bot further, the next step is fields on
`SendToUser`, not ids.

Not every search gives cards. A `WebSearch` hit is a page, not a story. Grok Bot's X posts are a
card kind of their own (`x`, CARD-TYPES.md:73). So `WebSearch`, the X tools and YouTube give
none, and Atlas links them in its words.

## Considered options

- **Keep `ShowInfoCards` for headlines.** Rejected: the card stays the model's words, and the
  reply can repeat it.
- **Keep the card in the tool's result, as Grok Bot does.** Rejected: the model would read every
  card's data again on each call, and a reopened chat would have to parse old results.
- **Show each card right after its message, as Grok Bot's app does.** Not done: Atlas's desktop
  puts info cards under the reply, before its Connect card, and that stays.
