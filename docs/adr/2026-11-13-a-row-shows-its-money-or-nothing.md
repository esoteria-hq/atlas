# A row shows its money or nothing

Status: accepted (2026-11-13).

A card's Grow, Save or Answer tag sits on the card itself. A row in a list (Needs you, Home's
Today's output, What Atlas did) ends in its money, the book's word beside the figure, or in
nothing: Answer is the open card's word, never a row's. Every card open on Needs you still carries
its tag, a question card included. A letter open inside a card group is a line of its card: the
group's head carries the tag, and the letter shows its own only when its figure differs (PR #312,
its ruling R190).

Before, every row on Needs you carried its tag too, and a list of cards with no figure read
"Answer" down its right edge, a word that said nothing the row didn't. The round 5 redesign (PR
#310, its ruling N2) let the eye run down the figures alone, every one ending on one edge. The
user chose that design over the old rule on 2026-11-13. `AGENTS.md`, `GLOSSARY.md` (Card category)
and the verify skill's explore check (`explore/atlas.ts`, `cardsCarryTheirTag`) say so.

## Considered options

- **Answer on every row as well.** It kept the old rule and its check unchanged. Rejected: the
  word repeated on most rows carried no information, and the figures stopped lining up.
