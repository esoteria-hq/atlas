---
name: competitor-mail-read
description: "Use for the newsletter pulse and sequence anatomy modules. Reads new mail at each competitor's research identity since the last pulse, classifies it, extracts positioning and offers."
---

# Read the mail

The dossiers are a folder, `dossiers/`, in the Project selected for this work (project_list): one folder per competitor, `_us/` for the user's own company. With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for it.

## Inputs
Competitor, research identity, last pulse timestamp. List its messages through the AgentMail connection (the using-agentmail skill).

## Steps
1. Pull every message since the last pulse.
2. Classify: newsletter, product update, sales sequence (from a named person, asks for a meeting or reply), transactional (confirmations, receipts), event, other.
3. For newsletters and product updates: extract the headline, the main announcement, positioning phrases (how they describe themselves and their customer), any pricing or promotion, any competitor named (including us). Append to dossiers/<competitor>/newsletters.md with date and subject.
4. For sales sequence: append to dossiers/<competitor>/sequence.md as day N since signup, sender, subject, the ask, the proof used, CTA. Never reply to competitor marketing or sales emails. Confirm links for subscriptions are fine. If the user explicitly instructs a specific reply, send exactly that through its send card and record it in sequence.md.
5. Note frequency: issues per week.

## Output
Per competitor: new issues with one-line summaries and links, positioning phrases that are new since last pulse, promotions, sequence progress ("day 6 of their nurture, third email asks for a demo"). Nothing if no new mail.
