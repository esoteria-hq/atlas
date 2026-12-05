# Domain Docs

How the engineering skills should consume this repo's domain documentation when exploring the codebase.

## Before exploring, read these

- **`docs/adr/`**: read ADRs that touch the area you're about to work in.
- **`scripts/glossary_words.json`**: phrases this repo avoids, each with the term to say instead.

If any of these files don't exist, **proceed silently**. Don't flag their absence; don't suggest creating them upfront.

## Use the project's vocabulary

When your output names a domain concept (in an issue title, a refactor proposal, a hypothesis, a test name), use the words the code already uses. Don't use a phrase `scripts/glossary_words.json` avoids.

## Flag ADR conflicts

If your output contradicts an existing ADR, surface it explicitly rather than silently overriding:

> _Contradicts ADR 2026-10-09-event-sourced-orders, but worth reopening because…_
