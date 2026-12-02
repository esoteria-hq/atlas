# The card saying an item is over closes it

Status: accepted (2026-11-16).

A card of Atlas's own work that tells the user its Open item is over closes that item as it is
published (`PublishResultCard`'s `closes_item`: done, not needed or dropped). The Wake-up's first
message carries the Decision model's verdict that the change ends the item it guessed
(`ends_item` and its score, at or past the yes threshold) beside that guess, and the note news
brings a joined card's work says to close the item the same way. An item that is closed takes no
more news (`one_card.where`): the card telling how it ended is the closing work's own, even
though a result card left on an item closed as done is still live. News can still reach a card's
work as its item closes. That work's card already belongs to the item, so it may say how the item
ended in a result, and it never has to reopen the item to publish.

Why: publishing a card ends the run. In live runs `2026-11-15-19-19-48-5244` and
`2026-11-15-20-14-43-79265` the user had asked to watch PR #512 until it merged. On GitHub's
"Merged #512 into main" three runs wrote that the watch was over ("which ends this watch", "The
watch is closed now that it's merged") and ended on that card, the item still open until its Next
check. The item's done-when read "merged … and the user has been told", so the card came first
and the close never came. The tool's description already said an item this work closed takes the
card reporting how it ended; no run followed it. In live run `2026-11-15-21-10-20-66436` the
merge's Wake-up did close the item, then gave the merge to the CI card with `join_card`. That
card's work was refused on the closed item ("That Open item is closed") and reopened the item to
publish.

## Considered options

- **Only pass the Decision model's verdict to the Wake-up.** Not enough alone: each run already
  knew the merge ended the watch and said so. The verdict is passed too, as a hint.
- **Refuse a card on an item the Decision model judged over unless the run closed it.** Rejected:
  the verdict is a guess the Wake-up checks, and a refusal keyed on it would turn the guess into a
  gate (`docs/adr/2026-11-15-one-run-per-open-item.md` rejected the guess as a key for the same
  reason).
- **Bring the item's check forward when the Decision model judged the change ends it.** Rejected:
  a second run to do what the first one knew, and a second chance for a "merged" card.
