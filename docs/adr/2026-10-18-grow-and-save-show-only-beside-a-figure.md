# Grow and Save show only beside a figure

Status: accepted; supersedes in part `2026-10-14-grow-and-save-cover-evidence-backed-productivity-benefits.md`.

A card's Grow, Save or Answer line reads as Akash designed it for the brand v5 front end: a figure, its book and what the money is for, "$14,000 Grow · Contoso's Q1 expansion", with How? opening how the figure was worked out and where its numbers came from. The figure is the open deal the work reaches, else Atlas's own estimate, which the line marks as one ("· Atlas's estimate"). A card with neither is an Answer, shown as the word alone.

The October 14 decision let a card show Grow or Save with no figure, beside Atlas's reason. In use those reasons described what the work did ("The read finds the deals that need a push this week") rather than what money it touched, so the line read as a random sentence. The rep chose on October 18, 2026 to return to Akash's rule: Grow and Save always come with dollars, and the question "what is this worth, and why?" always has an answer on the card.

Atlas still records its long-term category and reason for every card of its work (`proactive_result`, `brief_category`); only what the card shows changes. An estimate now carries what it is for (`basis`), its arithmetic (`how`, using only figures the work's sources show) and where its numbers came from (`source`), so How? reads the same for an estimate as for a deal. The rule is applied where the line is drawn (`desktop/src/renderer/app/approvals/CategoryLine.tsx`), which the desktop and the website share. Atlas is never asked to invent an estimate to reach Grow or Save: with no supported figure the card is an Answer.
