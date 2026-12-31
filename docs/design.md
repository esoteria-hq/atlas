# Atlas's design: the app

The one page to read before drawing anything in the app. It says how Atlas looks and behaves, and
names the file that holds each part. The values live in code; where this page and the code
disagree, the code is right and this page is a bug.

Reasons are in `docs/adr/`; one page's own detail is in `docs/guides/desktop/`.

## What it should feel like

A sheet of paper, with Atlas over it. Atlas does the work; the screen shows what came of it and
what is left for the user, seen before it is read. Six ideas make it Atlas's and nobody else's:

- **Light.** Atlas is the one light on the page: they cross it by the hour ("Atlas", below). Keys, plates and leaves are lit from above, and under
  the hand a leaf lights up.
- **Print.** Pictures are printed: a face in dots, a teammate in fine lines. A
  person is a face in their own tone (`Face`), a day is a leaf (`DayLeaf`), a thing to press that
  stands for a kind of work is a solid icon on a lit key (`Plate`).
- **Layers.** Ground, sheet, leaf, lifted leaf, window: five heights, each with one shadow
  (`shadow-sheet`, `card`, `raise`, `ask` for an ask box, `pop`). Depth says what is in front;
  a hairline box says nothing.
- **Stacks.** Things of one kind stand one behind the other, the first whole and the next an edge
  each ("Stacks", below).
- **Sideways.** A page is walked along, not scrolled down: its things stand side by side in named
  stretches ("The walk", below).
- **Few words.** A picture, a face, a date or a key first; words only for what they can't say.

Five rules settle most questions:

1. **One of each thing.** One field, one switcher, one window, one menu, one orb, one time format.
   Need something new? Extend the shared part, never draw a second.
2. **Colour arrives, it doesn't sit there.** A tile at rest is paper and ink; only a face, a
   real cover, an app's logo and a dot are in colour. Atlas has two lights, amber and ice: they come up under the
   hand, and through a line as it fills.
3. **What opens floats in front.** Never a drawer from an edge, never a form that pushes the page.
4. **One ink key to press.** A view has at most one solid black key that does something: the next
   thing to do. What is chosen or on is ink too, flat, with no lip: a tab, a segment, a switch.
5. **Nothing moves by itself but Atlas.** Rows, keys and windows keep their place while work goes on.

## Light and dark

The pages are plain paper (`docs/adr/2026-12-26-things-stand-in-stacks.md`). There is no picture, texture or pattern behind them or on
a card, and none is to be added: what is on a page is the user's own.

- **Both themes are the real one.** Each is drawn, not turned over: on light, depth is shadow; on dark, it is a lighter surface with a fine edge.
- **One key** (`app/home/ThemeKey.tsx`), at the top right of Home, goes between them, out from where it was pressed (`lib/wipe.ts`). It
  shows the light it goes to. Dark is the dark last worn, so nobody loses Obsidian. Settings has them all.
- **Room is the ornament.** Home is balanced on its hour: the hour and the asks stand a little over the middle of the room the day's
  things leave, at every size of window.

## The walk

A page of things is a lane (`Walk` and `WalkGroup`, `components/walk.tsx`, in a `Page` whose `measure`
is `walk`). The page keeps the window's height and never scrolls down; the lane starts under the title
and runs off the sheet's right edge, so the next thing is always half in view.

- **Stretches say what a label would.** Things stand in named groups in the order that matters: what
  waits on the user first, then by time or distance. A group's name stays in view while any of it is.
- **The rule** under it is Home's clock's: a mark for each thing, in its own ink, a frame round what
  is in view, the groups' names under it. Pull it or press it. A lane that
  fits has no rule.
- **What rises under the hand is pressed as a whole.** A card that opens is a key all over; what else can be pressed
  stands over it. A small word that is pressed has 24 px of room at least.
- **Every way of moving works.** Two fingers sideways, a wheel (which goes sideways when nothing under
  the pointer can go down), the arrow keys, Tab, the rule, and the key at each of its ends. No snapping while the hand is on it.
- **Two rows, one or three** by the window's height (`walk-rows`), and a thing's own size stays the
  same: a taller window shows more, never bigger.
- Give each thing `data-walk-item`, its value the name of its ink, or empty.
- **What still goes down:** a conversation, a document, a form, and a long list being searched. One
  thing inside a card may scroll; a lane never holds another.

## Stacks

One thing behind another, and one press to see them all. Nothing is gone through one after the other.

- **On Home** (`components/stack-hand.ts`, `app/home/stack.css`) what waits, the day's meetings and what came in are a
  stack each: the first whole, an edge of the next two, its name and how many over it. The name and the edges are one
  key as wide as the stack. Pressed, it opens: a row each, all of them read at once, any of them one press away, its keys
  in its own row and its words making room for them. The stacks beside it keep their paper and quiet their words. The
  second press of a pair reaches no row. Opening one shuts the stack behind it; Escape, the name again or a press elsewhere shuts it.
- **On a lane** (`components/pile.css`) cards pile at both ends: walked past, a card slips behind the next; what is to come
  waits as edges at the right. At each end of the rule a key says how many more there are and walks a whole view (`More` in
  `components/walk.tsx`). Pressed, an edge comes to the start of the view; from the keyboard a card always comes wholly into
  the clear. It is tied to the scrolling itself, so nothing runs and nothing is drawn again. A lane of lines, not cards,
  is `flat`.
- Order and place go by where a card is laid, not where a pile draws it (`lib/laid-out.ts`).
- Paper further back is a shade darker, and the leaf in front shades the one behind.

## Colour

Tokens: `desktop/src/renderer/app/main-window.css` (`@theme`, then Dark and Obsidian). Never a hex
in a component; `desktop/scripts/check-brand.mjs` fails a colour that isn't the brand's.

| Token | Light | Use |
|---|---|---|
| `paper` | `#f3f2f4` | The window behind the page, a quiet panel |
| `paper-2` | `#ffffff` | The page, cards, fields, windows |
| `paper-3` | `#edebf0` | A tray, a pressed row, a mark's tile |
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

**Two lights.** `--amber` and `--ice` (`main-window.css`), and the one gradient between them,
`--ice-to-amber`, which goes through pale light and never through violet. Amber also says that
something is the user's; beside a figure the two are money kept and money made, as ever.

**The hand's light.** Under the pointer a `.leaf` prints: fine dots of light come up through it,
amber at the pointer and cooling to ice, fuller near it, and go when it leaves (`--print`,
`--print-full`; `lib/hand-light.ts` says where the hand is). Small words are said darker meanwhile. It
is never a blur, a glow or a coloured shadow: a soft gradient behind a card is anybody's, the print
is Atlas's.

**The six inks** (`lib/lights.ts`; `[data-light]` in `main-window.css`) are stops on one sky from ice to
amber: ice, tide, indigo, mauve, rose, amber. There is no yellow and no green. A person's face is
shaded in one of the first five, like a moon, by their name; it is the one place they are seen. The
icon of a thing still names its kind's (`components/icon-light.ts`), and `amber` is the user's move.

- At rest colour is only in faces, real covers, apps' logos and dots. Icons are ink.
- As the hand comes to a thing its icon takes one of the two lights (`--lit-ink`): ice, or amber where
  it is the user's move.
- **What waits on the user has an amber dot**: at the corner of its key (`Plate`'s `ink` tone), beside
  a tab's word, in a chip. Someone the user owes is a chip of ink with an amber flag; a reply they
  wait for is an outline and nothing in it.
- A face takes one of five by the person's name, never amber.
- A box round a label (`move-chip`) means it is the user's to do, with an amber dot. Everything else a
  label would say is plain words. One of them on a thing at most.
- A figure is ink and bold. The colour is in the dot beside it, never in the number.
- An unread dot, a search hit, a focus ring, a live call and a teammate are ink, not one of the six;
  `check-brand.mjs` names the few files that draw money and fails the rest.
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
| `text-page` | 36 px, 500 | The page's title, once. Home's clock is the one larger figure |
| `text-title` | 17 px, 500 | A window's or a section's title |
| `text-row` | 15 px | The words of a conversation |
| `text-body` | 14 px | Rows, body, keys |
| `text-meta` | 13 px | Second lines, tabs, small keys |
| `text-faint` | 12 px | Section labels, times, chips |

Sentence case everywhere, and never capitals for a label.

## Shape and space

- Corners: `rounded-inset` 10 (fields, tiles, trays), `rounded-paper` 10 (small cards),
  `rounded-paper-2` 16 (cards, windows, menus), `rounded-sheet` 18 (the sheet, a page's one big leaf).
  A key is 10, a small one 9, a large one 14 (`ui/paper.css`); a chip, a tag and a tray's segment 6.
  Only a face and a dot are round: no key is a pill, and a switch is a slot with a corner of 7.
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
| Views of one page | `Tabs` (`page.tsx`): words, the one that is up a flat key of ink; what one line can't hold folds under More | A second row of tabs |
| One choice of a few | `Segmented` (`ui/segmented.tsx`): a tray, the chosen one a flat key of ink | Radio dots |
| One choice of many | `Select` (`ui/select.tsx`) | The system's `<select>` |
| Typing | `FIELD_LOOK` (`ui/field.ts`), `Textarea` | A grey or boxed field |
| A field's words | `FIELD_LABEL`, `FIELD_GROUP` (`ui/field.ts`) | Capitals, a grey 12 px label |
| A day, a time | `DateField`, `TimeField` (`ui/date-field.tsx`, `ui/time-field.tsx`) | `<input type="date">` |
| Yes or no in a form | A checkbox (`ui/paper.css` draws it), or `Switch` when it acts at once: a tick in a slot, ink when on, lit from ice to amber under the hand | The system's, a round knob |
| How far along | `Progress` (`progress.tsx`): a line filling from ice to amber | A bar of its own |
| A place on a line | A tick 4 px wide, as on Home's clock (a range, a level, a deal's stage) | A round handle |
| A key | `Button` (`ui/button.tsx`) | A styled `<button>` |
| A form, detail or confirm | `Modal` (`modal.tsx`), or `DialogContent` with `size` | A drawer, an inline panel |
| A few actions on a thing | A menu under its key (`ui/dropdown-menu.tsx`) | A window |
| Work going on, in place | `WorkingDots` (`working-dots.tsx`) | An orb, a spinner |
| Things to go through | `Walk`, `WalkGroup` (`walk.tsx`) | A grid that wraps, a column of sections |
| What a start, a card or a row to press is about | `Plate` (`plate.tsx`): 32, 40, 56 or 80 px, in ink; its `ink` tone, with an amber dot at its corner, is what waits on the user | A tile on a row that only says something: that has a bare icon |
| A person | `Face` (`face.tsx`), 24 to 72 px, in one of five inks picked by their name | A ring, a badge |
| A few people together | `FaceStack` (`app/rolodex/Faces.tsx`): three at most, each over the last | A list of names |
| A piece Atlas made | `Cover` (`app/make/Cover.tsx`), its shape its kind's, showing what is inside (lines of dots until that is read), its name under it | A file icon |
| A work area | Its name and one live figure (`app/work/AreaTile.tsx`) | A picture, its rail icon enlarged |
| A teammate, large | `TeammatePortrait` (`app/teammates/`): their mark in a rosette of fine lines, drawn from their name | A photo, an invented face |
| What passed with someone, and what is ahead | `Timeline` (`app/person/Timeline.tsx`): one line of days with today on it | A list of touches |
| A day in a row | `DayLeaf` (`face.tsx`) | The date in words |
| What is chosen, in a tray, a tab row or the rail | `Lamp` (`lamp.tsx`), which glides to the next choice | A background that blinks from one to the other |
| Something to press that is a thing, not a word | `.leaf` (`main-window.css`): it rises 2 px | A bordered box |
| An icon | `Icon` (`icon.tsx`), 14, 16, 18, 22 or 28 px | lucide, an emoji |
| A title with room for a line or two | `CutWords` (`cut-words.tsx`): cut after a whole word, whole on hover | `truncate`, which cuts in a word |
| Nothing yet, or a failed read | `Empty`, `ReadFailed`, `Skeleton` (`page.tsx`) | A blank page |

**Counts** read "Title · 4", never "Title (4)".

**Icons** (`icon-paths.ts`). One family, the rail's included, on a 20-unit grid: a line of 1.5, round
ends, the same circle, square and page under every icon that has one. Each is a `body`, a `cut` inside
it and a `line` outside. Chosen, or on a `Plate`, the body fills with ink and the cut turns to paper.
An icon means one thing wherever it stands, so a new thing takes one nothing else wears. A card from an
app with a logo wears the logo (`app/approvals/app-logo.tsx`).

**Keys.** Lit from above: a bright lip, a fine edge, a small corner. `primary` once per view; `quiet`
(white, hairline) for its neighbours; `ghost` for the least of them. A list of offers has no
`primary`: each row's key is `quiet`, and hovering a card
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

**Atlas** (`docs/adr/2026-12-25-atlas-is-the-sun.md`). One orb, a small bead of dark glass, and it is
the sun: it stands where the hour puts it, 54 px on Home and 38 at the head of any other page, clear of
the page's words and keys (`components/orb/SunWay.tsx`, `app/shell/AtlasSun.tsx`). Beside it float the one or
two things Atlas would say there. It turns as a page is walked and as a stack is dealt. There is no box at a page's foot. The box comes when it is
reached for: press the orb, type anywhere, or pull Home down (`components/ask-float.tsx`,
`components/orb/use-reach.ts`), and the orb flies into it. A chat, a new chat and Make keep their
box. Pulled off its place, the orb perches where it is left. It is the same bead as the capsule's
(`BEAD` in `components/orb/atlas-orb.js`), and it draws nothing once nobody is there. No page draws
another.

**The rail** (`app/shell/nav.ts`) is three groups a gap apart, named only to a screen reader: "Your
day" (Home, Needs you, Calendar), "Your business" (Work, People, Library) and "Atlas" (Routines,
Plugins); then the Team and the chats. A press on Work opens Work; the arrow at its end opens the areas
in a menu. A document lights Library's row, a meeting Calendar's. Connectors is a tab of Plugins. The
account menu at the foot holds Settings, Memory, Activity and Send feedback.

**Home** is one screen: the hour, what waits in two numbers ("1 blocked · 16 to approve", the same words
as Needs you, `waitingWords`) and what to ask, with open paper round them, and along its foot
three stacks: Needs you, today's meetings and what came in. A leaf opens over the row.
A leaf's keys are inside it, on a line it rises by: a hand that has to leave a thing to reach its keys loses them. What
opens over something never cuts through it: what it would cut steps back whole (`components/step-back.ts`).

**A person's page** is what matters now, then their timeline, then what Atlas knows: no tabs.

**Settings** is seven places (`SECTIONS` in `settings-parts.tsx`): You, Rules, Voice, Models, Spending,
Privacy and vault, Computer. Rules opens with Stop everything, the one key that halts Atlas. A new
setting joins one of them; a link still names its part.

**A teammate** is a mark: a figure of ink dots on a pale disc, the orb's own material
(`app/teammates/teammate-marks.ts`, `docs/adr/2026-12-22-teammates-are-marks-of-ink.md`). Atlas's is
the orb in miniature. It turns while they work. No colour, no initial, and their name always beside it.

**A time** is "9 am", "2:30 pm", "midnight" (`shared/clock-words.ts`) wherever the app says one.

**Money** is a dot, the figure in bold, then what it is: "● $40,000 to earn" or "to save" for what may
happen, "● $5,000 earned" or "saved" for what has (`Money` in `book-mark.tsx`, `bookWord` in
`lib/words.ts`), and no other words for it. In a row of names the word may be a screen reader's alone.
Only an open card's head puts it in a pill.

**A field on one line** is 36 px, the height of a key, whatever it holds: words, a day, a time or a
choice.

## Motion

`--dur-tap` 120 ms, `--dur-swap` 200 ms, `--dur-enter` 250 ms, on `--ease-paper`. A window rises a
few pixels as it fades in. Reduce Motion turns all of it off. Nothing loops unless something
is under way or the user is there: the orb, a teammate's mark and the working dots while Atlas works, the recording dot
while it records, a skeleton while a page is first read, a bar while a file moves.

The lamp's glide is 280 ms; a leaf rises in 220; a page arrives from the top down in 360, and
Atlas glides to their place over it in 760. A key press shows at once: nothing opened from the keyboard waits on motion.

**What the hand does** is an extra: nothing is reached only this way. Light prints under the pointer on a
leaf, and follows it over the main key (`lib/hand-light.ts`), and an icon makes one small move as its key is touched.
Home's clock pulls along the day (`app/home/HomeClock.tsx`): Atlas goes to that hour, the line above
names the meeting there or says Free, and let go it comes back to now.

## Words

First ask whether a word is needed: the title, a tile, a face or a key may already say it. A line
under a title says a fact the user would miss, never what the page is for. A second line in a row
tells two rows apart, or goes. A key's hint is its keycap. Words cut from sight stay for a screen
reader where they carried meaning.

Plain, short and exact, in the user's words. Say what happened and what to do next: "This Slack
message didn't go, and nothing was posted." No em dash, no exclamation mark, no emoji, no
"successfully", no "please". Times are "6:09 am" and "Every day at 6 am". Example text in a field
describes itself ("name@company.com"), and names nobody.

**Saying no** on a card has two words beside Not now: "Discard" for what Atlas drafted (an email, a
message, an invite), "Deny" for everything else it asks to do. An offer has Not now alone.

**What a yes covers is in sight**: every field, the whole of a note, who gets access and whether they
can edit. What runs past six lines says "Read all". Only the exact call, the app's own references and
what the title already says fold under Details.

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
