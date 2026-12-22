# Atlas's design: the app

The one page to read before drawing anything in the app. It says how Atlas looks and behaves, and
names the file that holds each part. The values live in code; where this page and the code
disagree, the code is right and this page is a bug.

Reasons are in `docs/adr/`; one page's own detail is in `docs/guides/desktop/`.

## What it should feel like

A quiet, exact tool. White paper, black ink, hairlines, and a lot of room. Atlas does the work;
the screen shows what came of it and what is left for the user. Nothing glows, bounces or sells.

Five rules settle most questions:

1. **One of each thing.** One field, one switcher, one window, one menu, one orb, one time format.
   Need something new? Extend the shared part, never draw a second.
2. **Colour is money.** Ice is Grow, ember is Save. Everything else is ink on paper.
3. **What opens floats in front.** Never a drawer from an edge, never a form that pushes the page.
4. **One ink key.** A view has at most one solid black key: the thing to do next.
5. **Nothing moves by itself.** Rows, keys and windows keep their place while work goes on.

## Colour

Tokens: `desktop/src/renderer/app/main-window.css` (`@theme`, then Dark and Obsidian). Never a hex
in a component; `desktop/scripts/check-brand.mjs` fails a colour that isn't the brand's.

| Token | Light | Use |
|---|---|---|
| `paper` | `#f3f2f4` | The window behind the page, a quiet panel |
| `paper-2` | `#ffffff` | The page, cards, fields, windows |
| `paper-3` | `#edebf0` | A tray, a pressed row, a mark's tile |
| `segment` | `#ffffff` | The chosen segment in a tray; raised in every theme |
| `ink` | `#121117` | Titles, figures, the one main key |
| `ink-2` | `#3f3d46` | Body text beside a title |
| `ink-3` | `#65626d` | Labels, times, second lines (4.5:1 on every fill) |
| `ink-4` | `#8e8b97` | Marks only, never words |
| `hair`, `hair-2` | ink at 12%, 7% | A field's edge; a card's edge and dividers |
| `grow` | `#68c4ff` | The dot and tint of money gained |
| `save` | `#ff8a3d` | The dot and tint of money kept |
| `warn` | `#b4361f` | A send that failed or can't be confirmed; an act that can't be undone |
| `work` | `#5b2a63` | Only while Atlas is working |
| `rec` | `#e23d28` | The recording dot |

- A figure is ink and bold. The colour is in the dot beside it, never in the number.
- Ice and ember are money's alone. An unread dot, a search hit, a focus ring, a live call and a
  teammate are ink; `check-brand.mjs` names the few files that draw money and fails the rest.
- A form's error is ink, not red.
- Themes are System, Light, Dark and Obsidian. Check a change in all three drawn ones.

## Type

Satoshi in 400, 500 and 700, the brand's one face; the system mono only for code, commands and keys
the user types. No other weight ships, so none may be asked for.

Satoshi's licence lets the app embed it and not share its files, so the source names Hanken Grotesk
and every build swaps Satoshi in, fetched from its maker (`desktop/brand-font.ts`). A desktop release
can't be built without it; the pages a self-hosted Atlas serves keep Hanken Grotesk, since the
licence stops us handing the files on.

Numerals are Satoshi's own. Its fixed-width set (`tabular-nums`) has a slab-footed 1 that looks
typewritten, so it is only for digits that stack in a column or tick: a table, a timer, line numbers.

| Class | Size | Use |
|---|---|---|
| `text-page` | 26 px, 500 | The page's title, once |
| `text-title` | 17 px, 500 | A window's or a section's title |
| `text-row` | 15 px | The words of a conversation |
| `text-body` | 14 px | Rows, body, keys |
| `text-meta` | 13 px | Second lines, tabs, small keys |
| `text-faint` | 12 px | Section labels, times, chips |

Sentence case everywhere, and never capitals for a label.

## Shape and space

- Corners: `rounded-inset` 10 (fields, tiles), `rounded-paper` 10 (cards), `rounded-paper-2` 16
  (windows, an ask box), full (keys, chips, trays' segments).
- Edges are hairline shadows: `shadow-line` at rest, `shadow-edge` under the pointer. Only what
  floats has a real shadow (`shadow-pop`).
- A page is `Page` (`components/page.tsx`): 1024 px of content, or 760 to read. Everything on it
  runs to the same right edge. Sections are 32 px apart; a section's label is 12 px above it.
- The narrowest window is 840 x 560. Nothing is cut or overlaps there.

## The parts

All in `desktop/src/renderer/components/`.

| To show | Use | Not |
|---|---|---|
| A page's frame and title | `Page`, `Section`, `SectionLabel` (`page.tsx`) | A hand-made heading |
| The line under a title | `Page`'s `stats` or `about`: one line, 13 px, `ink-3` | A second line, another size |
| Views of one page | `Tabs` (`page.tsx`); what one line can't hold folds under More | A second row of tabs |
| One choice of a few | `Segmented` (`ui/segmented.tsx`) | Black selected chips, radio dots |
| One choice of many | `Select` (`ui/select.tsx`) | The system's `<select>` |
| Typing | `FIELD_LOOK` (`ui/field.ts`), `Textarea` | A grey or boxed field |
| A field's words | `FIELD_LABEL`, `FIELD_GROUP` (`ui/field.ts`) | Capitals, a grey 12 px label |
| A day, a time | `DateField`, `TimeField` (`ui/date-field.tsx`, `ui/time-field.tsx`) | `<input type="date">` |
| Yes or no in a form | A checkbox (`ui/paper.css` draws it), or `Switch` when it acts at once | The system's |
| A key | `Button` (`ui/button.tsx`) | A styled `<button>` |
| A form, detail or confirm | `Modal` (`modal.tsx`), or `DialogContent` with `size` | A drawer, an inline panel |
| A few actions on a thing | A menu under its key (`ui/dropdown-menu.tsx`) | A window |
| Work going on, in place | `WorkingDots` (`working-dots.tsx`) | An orb, a spinner |
| An icon | `Icon` (`icon.tsx`), 13, 16, 18, 22 or 28 px | lucide, an emoji |
| Nothing yet, or a failed read | `Empty`, `ReadFailed`, `Skeleton` (`page.tsx`) | A blank page |

**Counts** read "Title · 4", never "Title (4)".

**Keys.** `primary` once per view; `quiet` (white, hairline) for its neighbours; `ghost` for the
least of them. A list of offers has no `primary`: each row's key is `quiet`, and hovering a card
never blackens it. A page's own keys sit at the right of its title, 30 px. `sever` and `deny` are for an act that ends or deletes something. A key says what it
does: "Create meeting", not "OK".

**Windows** (`docs/adr/2026-12-22-what-opens-floats-in-front.md`)

- `sm` 440 px for a question, `md` 560 for most, `lg` 720 for something read or a grid.
- The foot is outside the scroll, its main key at the right end, Cancel to its left, and a delete
  or an aside alone at the left end.
- Escape and a press outside close it; with words typed, a press outside does nothing and Escape
  leaves the field first. Focus returns to the key that opened it.
- The right side of the screen holds only what the user works beside: a chat's files, browser,
  document or code.

**The orb** (`docs/adr/2026-12-22-one-orb-on-every-page.md`). One, 30 px, at the top right of every
page, drawn by the shell. No page draws another.

**A teammate** is a mark: a figure of ink dots on a pale disc, the orb's own material
(`app/teammates/teammate-marks.ts`, `docs/adr/2026-12-22-teammates-are-marks-of-ink.md`). Atlas's is
the orb in miniature. It turns while they work. No colour, no initial, and their name always beside it.

**A time** is "9 am", "2:30 pm", "midnight" (`shared/clock-words.ts`) wherever the app says one.

**Money** is a dot, the figure in bold, then its word: "● $40,000 Grow" (`Money` in
`book-mark.tsx`). In a row of names it may drop the word. Only an open card's head puts it in a pill.

**A field on one line** is 36 px, the height of a key, whatever it holds: words, a day, a time or a
choice.

## Motion

`--dur-tap` 120 ms, `--dur-swap` 200 ms, `--dur-enter` 250 ms, on `--ease-paper`. A window rises a
few pixels as it fades in. Reduce Motion turns all of it off. Nothing loops unless something
is under way: the orb, a teammate's mark and the working dots while Atlas works, the recording dot
while it records, a skeleton while a page is first read, a bar while a file moves.

## Words

Plain, short and exact, in the user's words. Say what happened and what to do next: "This Slack
message didn't go, and nothing was posted." No em dash, no exclamation mark, no emoji, no
"successfully", no "please". Times are "6:09 am" and "Every day at 6 am". Example text in a field
describes itself ("name@company.com"), and names nobody.

## Before calling it done

1. From `desktop/`: `bun run typecheck`, `bun run lint`, `bun run test`; then `scripts/check changed`.
2. `.claude/skills/verify-atlas/look.sh` opens every page, window and chat card in the real app, wide
   and narrow and in each theme, and fails on what a user would call broken. CI runs it on Linux and
   on a Mac. Then look at the pictures yourself: it can't see ugly. A new page, window or card is a
   line in `look.mjs`.
3. Try it empty, full, failing and offline, and once with the keyboard alone.
4. Ask whether the pattern is right, not only whether it matches: would this open here, this way,
   in an app designed today?
5. Changed a rule on this page? Change the page in the same commit.
