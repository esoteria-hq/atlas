---
name: domain-modeling
description: Build and sharpen a project's domain model. Use when discussing codebase terminology, editing the avoided phrases in scripts/glossary_words.json, or recording or editing an ADR.
disable-model-invocation: true
---

# Domain Modeling

Actively build and sharpen the project's domain model as you design. This is the *active* discipline: challenging terms, inventing edge-case scenarios, and writing the avoided phrases and decisions down the moment they crystallise. (Merely *using* the code's words is not this skill: that's a one-line habit any skill can do. This skill is for when you're changing the model, not just consuming it.)

## File structure

```
/
├── scripts/
│   └── glossary_words.json           ← avoided phrases, each with the term to say
└── docs/
    └── adr/
        ├── 2026-10-09-event-sourced-orders.md
        └── 2026-10-12-postgres-for-write-model.md
```

Create files lazily: only when you have something to write. If no `docs/adr/` exists, create it when the first ADR is needed.

## During the session

### Challenge against the code's words

When the user uses a term that conflicts with the words the code already uses, or a phrase `scripts/glossary_words.json` avoids, call it out immediately. "The code means X by 'cancellation', but you seem to mean Y. Which is it?"

### Sharpen fuzzy language

When the user uses vague or overloaded terms, propose a precise canonical term. "You're saying 'account': do you mean the Customer or the User? Those are different things."

### Discuss concrete scenarios

When domain relationships are being discussed, stress-test them with specific scenarios. Invent scenarios that probe edge cases and force the user to be precise about the boundaries between concepts.

### Cross-reference with code

When the user states how something works, check whether the code agrees. If you find a contradiction, surface it: "Your code cancels entire Orders, but you just said partial cancellation is possible. Which is right?"

### Record avoided phrases inline

When a term is resolved and a phrase should no longer be said, add it to `scripts/glossary_words.json` right there: the phrase, lowercase, mapped to the term to say. Don't batch these up: capture them as they happen. `scripts/glossary_words.py` refuses each listed phrase in the lines a change adds.

### Offer ADRs sparingly

Only offer to create an ADR when all three are true:

1. **Hard to reverse**: the cost of changing your mind later is meaningful
2. **Surprising without context**: a future reader will wonder "why did they do it this way?"
3. **The result of a real trade-off**: there were genuine alternatives and you picked one for specific reasons

If any of the three is missing, skip the ADR. Use the format in [ADR-FORMAT.md](./ADR-FORMAT.md).
