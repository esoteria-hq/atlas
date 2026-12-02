# Cards take Grok Bot's layout in Atlas's look

Status: accepted (`.scratch/card-parity/`)

Atlas's cards already work like Grok Bot's in chat (`2026-10-30-chat-cards-follow-grok-bots-card-workflow.md`),
but each card kind arranged its parts its own way. The user wants every card to read as one Atlas
product, the same on Home and in chat, and to cover the cards Grok Bot shows wherever Atlas can do
the work (Grok Bot 0.78.1, read from its installed app and PR #166).

So every card takes Grok Bot's **layout** and keeps Atlas's **look**. The layout is the order of a
card's parts: a top line (icon and source; Home adds where it came from; the Grow/Save/Answer worth
and the time at its right), a title that asks a question on a permission card, a one-line summary,
the exact request folded under Details, the body, a rule box when a rule is involved, the keys
right-aligned with the main key last, "always"-type choices in a menu at the left of the key row,
and any warning as a caption under the card. An answered card shrinks to one line. The look is
Atlas's paper: the white sheet, Atlas's type, black keys. The main key is always black, with a
cobalt dot on a Grow card, an oxblood dot on a Save card and no dot without a figure; Grok Bot's
orange warning key is not taken.

Grok Bot's cards Atlas now matches: the approval card's wording and paused-by-rule box, the
expired card's Always allow next time, the draft's in-place editing and approval menu, the
one-click question, the full Take over card, the Secure Form row and panel, the saved-login row
with its new-website check, the in-chat key, the Mac app card, the receipt, and headline, product
and shipment cards. Coding and team cards, weather and places, per-turn connector grants, Mac
commands, meetings, notifications and appearance are left out: Atlas either has no such work or
covers it another way.

**Considered Options**

- **Grok Bot's look as well as its layout** (24px corners, grey pill keys, orange warning key).
  Rejected: the user wants cards to look like Atlas, and the look is shared with every other
  page.
- **Keep each kind's own arrangement and only add the missing cards.** Rejected: the user found
  the cards hard to read as one product, which is the problem this solves.

**Consequences**

- Where Grok Bot falls short, Atlas keeps its own behaviour: a typed "send it" presses the card's
  own Send (Grok's leaves the card pressable), a failed rule save is reported (Grok's silently
  allows once), closing the screen gets a check (Grok's does nothing), and Save to Drafts works
  (Grok's is switched off).
- The Secure Form loses Dismiss and Do it on the screen in the renderer, as Grok Bot's desktop has
  neither; the user declines by saying so in chat.
- A saved login is filled with a visible row, and a website the login isn't saved for asks first.
  This narrows the sign-in invariant in `AGENTS.md`, which now names the check.
- Amends the chat-cards and Auto Review ADRs (their 2026-11-02 sections).
- 2026-11-04 (`.scratch/home-today-output/issues/05-card-state-in-the-pill.md`): the pill at the
  right of the top line carries the card's state, not only its worth: a grey clock while Atlas
  works on it, a green tick once done, a dark-red alert with one line of why under the title once
  it failed or paused (the fix as the main key when the reason has one), grey once it closed
  without going. The status box under the keys is gone from every card, and a chat card, carrying
  no worth, shows no pill while it waits.
