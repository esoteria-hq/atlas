---
name: "apprentice-blueprint-writer"
description: "Use this when Apprentice turns mined sources, transcripts and recording step lists into a filled, signed-off workflow doc plus one SKILL.md draft per bot for another AI to build from."
---

# Apprentice blueprint writer

Sources + transcripts + step lists -> filled workflow doc -> sign-off -> build handoff. Any field.

## 1. Mine
Read the sources the user points to (wikis, SOPs, tickets, shared drives, chat threads, repos). Log each as a cited source. Read only. Never edit them.

## 2. Outline first
Write only trigger, rails and decision points. The expert confirms this outline before any detail is written.

## 3. Fill
Copy **apprentice-workflow-template** and fill every section, including the capture checklist (2a-2d) and the bot-per-step split. Every step cites a document, ticket, or recording/transcript timestamp. Unknown = OPEN. Never guess figures, rules or tool behavior.

## 4. Visual
A mermaid flow: rails as boxes, decisions as diamonds, escalation to a human as its own node.

## 5. Exception passes
For each step ask: "What goes wrong here, and which rail handles it?" No rail means escalate to a human.

## 6. Sign-off
`DRAFT -> REVIEWED -> SIGNED OFF`, field by field with the named owner. No OPEN items at SIGNED OFF. Any later change needs a new sign-off.

## 7. Handoff
- Give the requester the doc plus one SKILL.md draft per bot in the split, using the template's SKILL.md mapping.
- Nothing is installed, built or shared automatically. Writing to any shared location needs the user's yes on the exact text and destination.

## 8. Blueprint export (on request)
A one-page, customer-free "how we extract workflows" doc: the method, the modes, the template outline. No customer, client or people names.

## Rules
- Placeholders for anything sensitive.
- No legal, financial, medical, security or compliance advice. Document what the expert does.
