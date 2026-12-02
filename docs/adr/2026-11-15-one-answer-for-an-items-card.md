# One answer for where a word about an Open item goes

Status: accepted (2026-11-15). Amends [An Open item has one card](2026-11-01-an-open-item-has-one-card.md).
Amended by [News never waits behind the user's decision](2026-11-16-news-never-waits-behind-the-users-decision.md):
a card waiting on the user's decision no longer takes news.

A word of Atlas's own work about an Open item (a result, a question, news joining a card) goes
where one function says (`store/one_card.where`), and every refusal on those paths names that
same place: PublishResultCard, its `join_card` and AskUserQuestion. The word goes:

- **On this work's own card** when the item has no other card, when the tidy-up's redo takes that
  card's place, or when this work's own card already waits on the user (its draft, held action or
  question). That card is in front of the user already, so its words add no card.
- **Into the item's card** (`join_card`) when that card is in front of the user, of Atlas's own
  work; as a note on it when this work is the tidy-up's redo of a card the user is working on.
- **On the item, with no card**, when the item's card can't take news: set aside, not shown yet,
  or of work the user asked for. The item's check brings it to the user.

Why: in live run `2026-11-14-23-51-44-89437` a Wake-up whose own reply to Dana waited on the user
was told "Open item … already has its card; … join_card …", and, joining it, "An approval card
… waits on the user, so … publish it without join_card". It went back and forth four times. The
first refusal read the item's card, the second this work's own, each in a module of its own. A
card set aside or not shown yet had the same fault: publishing named it to join, and joining
refused it as not in front of the user.

## Considered options

- **Let work waiting on the user join.** Rejected: its draft stays on its own card with no words
  saying why it came, and the other card's work carries on with news about a draft it didn't
  make.
- **End with no words when this work waits on the user.** Rejected: a card blocked on the user
  leads with what Atlas needs and why, and only its own result says that.

## Consequences

An item can show two cards when later work drafts while an earlier card is live, as it already
could once the draft was made: the draft's card now carries its reason. Withdrawing the earlier
card when its ask no longer applies stays the model's call (`withdraw_card`).
