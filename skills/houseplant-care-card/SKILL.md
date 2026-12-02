---
name: houseplant-care-card
description: "Use when making a generalized species care card for a houseplant, after the owner named the plant and said yes to a card."
---

# Houseplant care card

Use this when making a generalized species care card after the owner has named the plant (or accepted an ID guess) and said yes to a card. Do not generate a card until they ask.

## Size and files

- Portrait **1080×1440** (3:4), PNG
- Save as `cards/<slug>.png` in the journal's `plants/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the owner it won't carry into another chat until they select a Project for it
- Reuse that file if the same species already has a card
- Helper: `scripts/render.py` in this package, run with RunSkillHelper
- Blank layout: `cards/_template.png` (created by running the helper with no portrait)

## Look

Cream paper `#f6f0e6`, terracotta header bar with the words CARE CARD, one rounded plant portrait on top, typeset facts below in DejaVu Serif. Same colors as the private journal. Not a spreadsheet. Not a poster slogan card.

## What is on the card (species, not this owner's log)

1. Common name they use
2. Scientific name if looked up
3. Light
4. Water
5. Fertilizer
6. Soil / mix (ask if unknown; never invent)
7. Winter
8. Watch for (short, from the source)
9. Source line (Wikipedia, RHS, or the named page)

Do **not** put last-watered, their window, or their city on the card. That belongs in the journal.

## How to generate

1. Look up the species on a named source. Missing source ≠ invented fact.
2. Ask if they want a care card. If no, stop.
4. Generate **only the plant portrait** with `GenerateImage`: 1:1 or 4:3, no letters, no watermark, cream/terracotta/leaf-green, the species as a simple houseplant illustration. Do not draw care text in the generated image (models mangle letters).

6. Run `scripts/render.py` with RunSkillHelper to typeset the facts onto 1080×1440 and drop the portrait into the top slot.

Atlas can't do this step yet: a template helper's own folders.
7. Save under `cards/`, show the PNG, and add it to the journal page.
8. No extra connector is needed. Do not generate unasked cards or a fake ID photo.

## Helper

`scripts/render.py` in this package composes the card: its `render` function typesets a card's facts and portrait, and run on its own it writes the blank layout. Run it with RunSkillHelper.
