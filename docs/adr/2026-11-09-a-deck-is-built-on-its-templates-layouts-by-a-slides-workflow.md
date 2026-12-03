# A deck is built on its template's layouts by the slides workflow

Status: accepted (2026-11-09).

Atlas wrote a deck as titles and bullets on one layout, with a few steps in the `pptx` skill
around it, so a report or recap as slides came out as a list of bullet slides, and the sales
skills for business reviews, three-whys and recap decks each carried a can't-do line for charts,
speaker notes and a template's own layouts. Now a deck is built by a method in two skills. The
`slides` skill has the main agent settle the outline and the template with the user: "On a new
deck, stop for the outline and for each sample" (`skills/slides/SKILL.md`:28), and "The user
approves the `family` result and the `storyboard` result before the next phase starts" (:56). The
`slides-executor` skill, listed and offered only to Subagents, has a knowledgeWork Subagent build
the deck phase by phase: a storyboard that gives each slide a layout "by the rules in "Layout
variety"" (`skills/slides-executor/SKILL.md`:139, the rules at :180), groups of "two or three
slides" (slides/SKILL.md:76), one fix pass, and a finish that checks "every slide for the defects
in "Render and check"" (slides-executor/SKILL.md:158, the defects at :163).

Atlas builds each phase with WriteDocument. A slide names a layout of the start deck (`Slide.layout`); every result lists
the deck's layouts, each with its placeholders by role and side (a Comparison layout's left
heading, left body, right heading, right body), which the slide's `body` and `placeholders` fill
in that order. A heading takes one line, a placeholder left empty is taken off the slide, and a
table or a chart drawn from data goes in a placeholder left empty, never over text. The slide
carries its sources in its speaker notes. A deck built from another deck, the user's template or
its own earlier version, keeps that deck's masters, colours, fonts and logos but not its slides,
and later edits rebuild it on the same deck. WriteDocument draws every slide it writes and looks
at each for the executor's defects that one slide's picture shows (overflow, overlap and text over
the title, contrast, crowding, small text, template text left), naming every slide that fails; a
storyboard is never failed for its plan text. The deck is a file in Atlas, on Documents once it
is sent, and goes to Google Slides only when the user asked (`save_to_drive` with
`google_format`, at the finish).

Two things are left out on purpose. When the user named no app, Atlas doesn't ask which one before
the outline: it builds the deck in Atlas and says it can go to Google Slides, and asks first only
when the user works in Slides, since Atlas leans to action. And the look doesn't check for "empty
space", "a bad template fit" or "a fallback font": asked to fail
empty space, the look failed every title slide (run 2026-11-09-13-32-04-8373), and one slide's
picture shows neither its template's fit nor the font it was drawn in.

## Considered options

- Scripts on the cloud computer: python-pptx and LibreOffice are there, but every
  deck would need the cloud computer awake, the scripts edit slide XML by hand, and the checks
  would be the model's own reading of renders. WriteDocument already runs without a cloud
  computer and checks what it writes.
- One skill, `pptx`, holding both the main agent's steps and the builder's: the two read
  different things at different times, so they stay apart. The executor is
  `subagent_only`, so the main agent's skill list grows by one line, and a chat's Skill query
  never offers the executor: a chat that found it would build the deck itself.
- A new child for the `finish` phase: it would need the working folder handed to it, and Atlas
  has none, so the build child, which holds every slide it wrote, also takes the finish.

## Consequences

- A deck can't be recoloured from a stored palette without the brand's template deck
  (`deck-brand-kit` keeps a can't-do line for it). A layout's picture placeholder takes no text;
  it holds the slide's one picture, a file the user sent in the chat or one Atlas made, named by
  its id (added after this decision, 2026-11-10), and otherwise stays on the slide, empty, for
  the user's own picture.
- Reading a template's layouts (`WriteDocument` in `inspect` mode) publishes nothing, so the
  user's template never becomes a file Atlas made that another chat could find.
- A storyboard is only its plan, one line a placeholder: the flag that spares it the deck's
  checks can't spare a finished deck, and it never goes to the user's drive.
- A deck's text takes its sizes from its layouts: WriteDocument refuses `font_size` for a deck.
- Atlas checks its own drawing of a deck, not the one Google Slides makes once it is imported.
- A skill that starts a deck (ebr-deck, three-whys, build-the-recap-deck) keeps the `slides`
  stops: only the user's own words ask for one shot.
- Where the live model kept drifting from the skill, code holds the line (PR #262's third run):
  a new deck's build brief past an unanswered storyboard is refused unless it quotes the user's
  words asking for one shot; a deck sent Unfinished keeps the turn open until the user is told
  what is left; a CheckDocument question's answer is never the deck's checks.
