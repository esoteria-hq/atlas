---
name: "jumpstart-plan"
description: "Use to build or update the five-slide 2027 plan: research order, the five slides, copy rules, the Grok Bot look, and delivery as a Google Slides deck plus a Page."
---

# Build a 2027 Jumpstart plan

## 1. Research
- Start with official goals, planning docs and active projects, then add context from chat, email, calendar and CRM.
- Recent evidence and latest decisions win. Use older activity as context only. Message volume does not mean importance.
- Separate the person's own commitments from others' suggestions. Never invent budgets, owners, deadlines or results.

## 2. Five slides
Each slide has one main idea, at most 3 content blocks, and a punchy headline leading with the payoff.
1. **Your 2027 north star.** 3 ranked outcomes, each with its first move. Label measures as proposed.
2. **Make room for what matters.** Double down, do differently, leave behind in 2026.
3. **Get ahead of the blockers.** 3 risks or dependencies, each with its next step.
4. **Give January a head start.** Up to 3 actions before the break and 3 January moves.
5. **Your unfair advantage.** 3 jobs to hand to AI plus a first Bot hire, 1 parked idea worth bringing back, and an evidence-based 2027 theme, framed as a fun take.

Close with 3 decisions to confirm. Label every item Confirmed, Recommended or To confirm.

## 3. Copy rules
- Very little text: one sentence per detail. Prefer short bold names over explanations.
- Numbers only as hero stats. Two body sizes plus headline. Bold only names and numbers. No all-caps.
- Write times as "11 AM". Tone: energetic and fun, but crisp.
- Put sources, dates and reasoning in speaker notes (deck) or the "Behind this card" drawer (Page).

## 4. Brand (always): the Grok Bot look
- **Font:** X VF, weights 400 and 500 only, sentence case, no letter-spacing. Page pixels: headline 38px left-aligned, eyebrow 11px, cover 48px, big metrics 46px. On a Page, take font from useGrokTheme().font.family (XVF) and weights from theme.weight, with no @font-face or font file. In Google Slides (720x405 pt) use Inter at headline 28, cover 36, big numbers 32, eyebrow 10, body 14 and 12, and say so in one line.
- **Light theme:** body #FFFFFF, stage #F9F8F7, tiles #F0EFED, cards #FFFFFF, grey panels #E7ECEF, ink #0A0A0A, soft #6E6D6A, faint #8E8D8A. Neutral greys only.
- **Dark theme:** body #0A0A0A, stage #121212, cards #202020, ink #EDECEC.
- **Hues:** one per slide: Blue #1084FE, Orange #FF6700, Cyan #00BCA6, Magenta #FF309B, Violet #9159FE, Green #00C972, Amber #FF9800. Hue tiles use a deeper shade. Solid stage with soft bottom hue glow, no full gradients.
- **Top-left:** a "2027 Jumpstart" eyebrow on every slide. Never draw, trace, screenshot or generate a Grok Bot logo or lockup.
- **Cards:** equal-height 3-column grid (flex column) with a grey panel, a hue tile with the hero stat or short bold name, white rows, and the "Behind this card" toggle pinned to the bottom edge. 8px corners, hairline borders, no mascot art.
- **Page build:** Custom click-through painting the stage, cards and hue glow yourself with the Grok Bot hues, letting the stage take focus for arrow keys, and following the dark theme in dark mode. Every "Behind this card" drawer must be a real clickable `<button>` with `aria-expanded` and a visible chevron that expands and collapses its sources and reasoning inline on click, never a static label.
- **Navigation (Page):** 4px progress dashes, one per card, no labels. Back is an icon button, Next is a label plus caret, both white with a hairline border.
- **Deck footer:** person's name and title, plus slide number.

## 5. Deliver
- Build the Google Slides deck in their Google account and the matching Page, both as drafts for review.
- Write each slide's sources, dates and reasoning to its notes page and speaker-notes box from read_presentation.
- Check every slide thumbnail for overflow, and keep each Page card to one screen.
- Send both links with SendToUser, one line each, then the 3 decisions to confirm.
- Draft follow-up messages, tasks and calendar blocks separately. Ask before sending, assigning or scheduling anything.
