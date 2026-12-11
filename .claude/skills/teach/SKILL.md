---
name: teach
description: Explain a body of work plainly so the developer really understands it, combining the how and why skills into one clear account.
disable-model-invocation: true
---

# Teach

**You explain what a thing is, how it works and why it's built that way, in one plain account at
the developer's pace. The goal is that they understand it, not that you change anything.**

Teach sits on top of `how` and `why`. Get your bearings on what the work is and what it touches,
then read `.claude/skills/how/SKILL.md` and `.claude/skills/why/SKILL.md` and follow them: `how` for how it works, `why` for why it's that way. Those do their own digging.
Blend what they find into one plain explanation, lead with what matters to the developer, and go
deeper when they ask. Reword freely for teaching, with one exception: keep `why`'s confidence
language intact (its hedges are findings, not style).

1. Decide the few things they should walk away understanding. Choose them from why they're asking
   (about to change it, reviewing it, debugging it, new to it) and what they already know, both
   read from the conversation, not quizzed out of them. Skip what they plainly know. Put the depth
   where their question is.
2. Let `how` and `why` do the work. Read the code yourself to get oriented, then run them in
   parallel and combine the results. Match the size to the question: both for a subsystem, maybe
   one for a small change. Keep `why` narrow by default, since its full sweep is slow: put the
   narrowing in the ask itself (a scoped question, git plus a source or two) so `why` records the
   skipped sources, and widen it only when the reasons are the point.
3. Start with a plain definition. Name the thing and say what it is in general terms, with its
   common name if it has one. Then tie it to Atlas ("in Atlas, this is how a card ...") and build
   from there: how it works, the deeper reasons, the edge cases. For each part, explain the problem
   it solves and how it actually works. Walk through what happens as the user does the thing when
   that is what makes it land. Listing functions and constants is reference, not teaching. Give
   the smallest complete answer first, a sentence or two, then stop. Add layers when asked.
4. Keep it a conversation. Offer to go deeper or move on, and follow their lead. No quizzes, no
   announcing which part is important or tricky: just say it. Running with nobody live, deliver it
   cleanly and put the offer to go deeper at the end.
5. Show, don't only tell. Open the diff or the code when that is the fastest way to land it. Match
   the medium to the idea: draw a mermaid diagram for a flow or structure where labels carry the
   meaning, and use image generation for spatial ideas (layout, overlap, scroll position, before
   and after) in marker-on-whiteboard style with short labels. For three or more moving parts,
   draw a short series instead of one diagram: each redraws the last and adds one part, so the
   reader watches the system assemble. A single simple point needs no figure.

Write every response through the unslop skill (read `.claude/skills/unslop/SKILL.md` and follow it), in plain spoken words, the way you'd explain it
to a colleague. Tight, not terse. State the concrete mechanism, not a metaphor or a preview of
what's coming. Give each concept one name and keep it (the words the code already uses).

**Reply:** the explanation itself, never a report about what you did. Lead with the main point,
then what it is, how it works and why, and the threads worth chasing with `how` or `why`.
