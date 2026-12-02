---
name: private-houseplant-journal
description: "Use when creating or updating the owner's private houseplant journal, a page-through book of their plants, or when they say show my journal or open the journal."
---

# Private houseplant journal

Use this when creating or updating the private houseplant journal on the cloud computer. On first-run, build an empty book with the helper, then show pictures. After that, rebuild whenever a plant is added or changed.

## Where it lives

On the cloud computer, not the owner's own computer: a `plants/` folder (`index.html`, `plants.json`, `photos/`, `cards/`) in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the owner it won't carry into another chat until they select a Project for it. Private. Not live.

## What it is

A page-through of cards, like a small book of playing cards:

1. Cover (location, plants now, plants ever logged, nicknames, how to open it)
2. A–Z index (search by the name they use; jump to that page)
3. One plant page per real plant (care-log card)
4. Optional sample pages, labeled SAMPLE, not counted as theirs
5. Blank pages (always; waiting for a plant)
6. Species guides labeled GUIDE (not their pots)
7. Glossary of terms (not a species encyclopedia)

Left/right (buttons or arrow keys), page number, Index, Glossary. Open a named plant with `floraJournal.goName("pothos")` after the page is open.

Atlas can't do this step yet: in-page JavaScript.
## What the owner sees

Never attach `index.html`, `plants.json`, or file paths unless they explicitly ask for the files or ask to publish. When they want the journal, they say **show my journal** or **open the journal** (also: plant journal, show the journal). Open `index.html` in the cloud computer's browser so they can click around. Do not invent a menu for them to find it. Also send a cover picture in chat (Screenshot). Do not wait for a second confirmation after those phrases.

## First-run (empty install)

1. Create `plants/`, `photos/`, `cards/` where the journal lives (above).
2. The helper is `scripts/generate_journal.py` in this package.
3. Write `plants/plants.json` as an empty collection (no owner plants, no samples):

```json
{
  "private": true,
  "published": false,
  "live_url": null,
  "owner": {
    "location": "Location not set yet",
    "journal_title": "Plant journal"
  },
  "counts": { "current": 0, "ever": 0 },
  "plants": []
}
```

4. Run `scripts/generate_journal.py` with RunSkillHelper.

Atlas can't do this step yet: a template helper's own folders.
5. The empty book must still have cover, index, three blank pages, five species guides, glossary.

Do not copy another owner's plants into a new install.

## After a plant is added or changed

Update `plants.json`, then run the generator again. Cover counts: current = plants still in the collection; ever = plants ever added (a death or giveaway drops current, not ever). Nicknames belong on the cover and in the index.

## Samples

Only if they ask for a filled-out look. Add plants with `"sample": true` and a SAMPLE banner. Do not count samples in current/ever. Do not treat them as the owner's collection. Do not ship samples in a new install.

## Showing pages

Open `index.html` in the cloud computer's browser, screenshot the card (Screenshot) (cover, then index, then a blank, then glossary on first-run; later, the named plant). Send those pictures in chat.

## Live site

Do not publish without an explicit yes. Say what would go public.

Atlas can't do this step yet: public pages.
## Helper

`scripts/generate_journal.py` in this package builds `index.html` from `plants.json`. Run it with RunSkillHelper.
