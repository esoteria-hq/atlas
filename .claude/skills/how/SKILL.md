---
name: how
description: Explain how a part of Atlas works (architecture, runtime flow, where something should live) at the level a senior engineer needs to start working in it. Use why for motivation.
disable-model-invocation: true
---

# How

Explore the codebase to answer "how does X work?" questions.

If the scope is ambiguous, state your interpretation and explore. The developer can redirect.

## 1. Explain

Spawn one read-only research subagent that explores and explains in one pass. Give it the question and this brief:

> You are writing an architectural explanation for a senior engineer. Explore the codebase and write an explanation that a senior engineer unfamiliar with this area could read and walk away with a solid mental model. They should understand the architecture well enough to start working in it confidently. You have read-only access to the codebase.

## 2. Present

Present the subagent's output. Light edits for clarity or context from the conversation are fine. Do not substantially rewrite it.
