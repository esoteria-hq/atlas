# The Rolodex

The Rolodex and a person's, a company's, a deal's or a topic's page. Moved from `desktop/AGENTS.md`.

- The Rolodex (`app/rolodex/`; `.scratch/rolodex-wiki/spec.md`, The app;
  `docs/adr/2026-10-23-the-rolodex-is-an-llm-wiki-of-markdown-pages.md`): the pages Atlas keeps,
  one per person and company, and one per deal with a story and per topic several people share
  (`docs/adr/2026-11-26-deals-and-topics-get-rolodex-pages.md`), as rows under their tabs
  (`PageRow.tsx`: initials, the name and the company, nothing more; a deal's company, stage and
  amount; who is in a topic, `rowLine`; what the user owes and when they last spoke are on the
  page). Everyone, Clients and Prospects are tabs, every other relationship one menu away; beside
  them, a second row holds Companies, Deals and Topics (`PAGE_TABS`), each shown while it holds a
  page, never in the menu of relationships (the user, 2026-11-26); Add someone asks Atlas in a
  chat. Every row is a page's top block as `rolodex.pages` lists it (`api/rolodex-pages.ts`),
  read a screen at a time (`useRolodexList`: the lit tab's list, `LIST_PAGE` rows, then Show more
  for the next; the first read brings Within reach's first `REACH_SHOWN`): the engine says which
  tabs hold each page (`shown_on`), in what order, and how many each holds (`counts`), and the
  desktop never works them out (`rolodex-tabs.ts` names each tab's engine list, `LIST_OF`; a
  colleague also shows under their relationship, Companies, Deals and Topics each hold their kind of page alone (none is on Everyone), You owe whom
  the user owes, Going cold who is quiet twelve days or more by `last_touch` with a relationship
  that goes cold, never someone left out; `docs/guides/api/rolodex.md`). The tabs and Find live
  in `rolodex-tabs.ts`, the page's sentences in `rolodex-words.ts`. Find narrows the rows on
  screen at once, then asks `rolodex.pages {words}` once typing settles and shows its answer, the
  tabs then counting it. Other pages read the Rolodex no wider than they show: ⌘K the people, deals
  and topics its words find (`rolodex.pages {words}`), the Calendar and a meeting the people their guests are
  (`usePeople(named)`, `rolodex.pages {named}`), an area's board its lists' first rows and counts
  (`useListRows`: `pipeline`, `vendors`, `waiting`), Send the link Everyone's first rows. While
  the first fill goes on
  (`first_fill.begun && going_on`) a line under the rows says how many people are left to read
  once the mail is read back (`people_left`), else how far back it has read
  (`reached_back_to`), and nothing once done. When a lost sign-in stopped it partway
  (`stopped_by`), a line under it, or the empty Rolodex's line in place of its welcome, says so by
  the app's name (and the account, when the user has more than one of that app) with Reconnect,
  which opens that connection's drawer on Connectors; while another source goes on, its progress
  line shows too. Within reach (`within_reach`: a page the user has
  never been in touch with, and the pages tied to it that they have, `via`) is `WithinReach.tsx`,
  its Show all reading the rest (`useWithinReach`),
  each name opening its page and Ask for the intro asked of the introducer only, in a chat of its
  own. No one is added by hand: Atlas writes the pages. Every Rolodex read is under `PEOPLE_KEY`,
  so `rolodex.changed` reads the page again. A row, a link, ⌘K, a meeting's people and a Trail or
  Memory link open a page through `open-page.ts`: `person` (or `company`, `deal` or `topic` for
  `companies/…`, `deals/…` or `topics/…`) with
  the page's path, or with an address the page holds, which `rolodex.page {handle}` finds.

- A person's, a company's, a deal's or a topic's page (`app/person/PersonPage.tsx`, all four
  screens): the page whole
  (`rolodex.page`), under the Rolodex in the rail, in one column the page's width. Under the head
  and the line, the top block's facts are one bar, On this page (`FactsBar` in `PageFacts.tsx`),
  folded at first to a line that sums them up (their first address, waiting on the user, left out,
  who owes how many, deals, how many pages it is tied to) and opening to the facts side by side, up
  to three across, stacked on a narrow window. Then At a glance (`PageGlance.tsx`;
  `docs/adr/2026-11-07-a-rolodex-page-leads-with-a-short-overview.md`): the page's `overview`
  (who they are, where things stand tagged Your move / Waiting on them / Standing, and Next), then
  the sections under a label of their own (The page, or The company), as folded rows, one per
  `sections` entry, each with its preview and opening to that section's markdown as the engine
  sends it, never rewritten; Show the full page / Fold it all at the label's end; a Touches
  section shows its newest three then Show all touches; Who owes what its soonest three then Show
  N more. The arrows walk the bar, its links while open, and the section keys as one list. A page with no overview yet (the engine writes one soon after the
  page changes, `docs/adr/2026-11-17-atlas-writes-a-pages-overview-ahead.md`, else on open, and
  says rolodex.changed) shows every row open. Each section's markdown, as the engine shows it to the
  user (the page's ask hands Atlas `body`), renders with chat's `Markdown` (`document` variant, `follow`): `page-links.ts` makes each
  `[[people/slug]]` / `[[companies/slug]]` / `[[deals/slug]]` / `[[topics/slug]]` (`[[…|words]]` keeps its words) a link named by the
  linked page, which opens that page in place, and a link to `raw/…` (or `../raw/…`) opens the
  source note (`rolodex.source`) in a drawer (`PageDrawers.tsx`). In the bar, the top block's
  facts (`PageFacts.tsx`: how to reach them under Contact, labels, Left out and
  who asked, the page's last change, who owes what, deals with stage, the CRM's stage when it
  differs, amount, close and everyone on them, and Tied to: the pages it links to and from). A
  company's Contact holds its website, the email domains the website doesn't say, and its people
  (the engine's `people`, from `rolodex_people.company_people`, which a company's ground reads
  too: the person pages naming it as their company and those on its deals naming no company, each
  with role and first address as their own page writes it), whom Tied to then leaves out; its
  folded line leads with the website or first domain and how many people work there. Its Show N
  more, like Who owes what's, is an arrow stop, and pressed moves the keyboard to the first row it
  showed. The
  head names their title and company (the company opening its page). The line (`page-line.tsx`)
  is the first of: left out; a reminder set; what the user owes, with Do it (handed to Atlas in a
  chat of its own after its Undo); a meeting with them today; a step of the user's that has
  lapsed ("Quiet since Apr 8. Still open from then: …") or gone quiet, either with a check-in to draft;
  what they owe; waiting on the user; else the last touch. Only what hasn't lapsed (the engine's
  `lapsed`) is ever Next or Waiting on. The page shows their page
  alone, never a card: a draft to them waits on Needs you, one raised in a chat in its chat (the
  user, 2026-11-07). Fix is the foot box (`PageAsk`,
  `rolodexPageAsk`, kept as `rolodex-page:<path>`, `page.ask` on `{kind: "rolodex", id: path}`):
  the user's words go to Atlas, which changes the page now, so the app never edits markdown; the
  head's Fix and the line's orb focus it, and a reminder said in it is taken as one (`take`).
  Remind me goes by the page's first address (`Reminder.tsx`, proactivity's). History
  (`rolodex.history {path}`) lists every change with who made it, why and when, and Undo on each
  (`rolodex.undo`); a refusal (a later change touched the same files) is said in the drawer. A
  path or address no page holds says "Not in your Rolodex", with Back to Rolodex.

- A deal's page and a topic's are a person's page with their own facts
  (`docs/adr/2026-11-26-deals-and-topics-get-rolodex-pages.md`). The head names a deal's company
  (a button to its page) and says `Deal` or `Topic`; the sections are headed The deal or The
  topic. A deal's On this page sums up its stage, amount, close and how many people are on it, and
  opens to Deal: its company, the stage with the CRM's word, the amount, the close and its people
  (each read from its company page's entry, the deal's one home); a topic's sums up how many people
  and companies it holds and opens to Topic: its people and its companies. Neither lists them
  again under Tied to. On a company's page, a deal written up on a page of its own (`page`) opens
  it from its name in Deals.
