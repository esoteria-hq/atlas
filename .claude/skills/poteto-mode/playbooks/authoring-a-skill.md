# Authoring a skill

**You own the skill's voice.** For a new or changed skill in `.claude/skills/`, or an `AGENTS.md`.

1. **Write it with the `writing-for-agents` skill**, and the `unslop` skill for the prose.
2. **Check it:** the frontmatter has `name` and `description`, the description says when to use
   it, every file and skill it names exists, and its links resolve (`python3
   scripts/check_docs.py`).
3. **Test what has structure:** a script the skill runs gets a test, and a rule a check could
   enforce becomes that check (the `correct` skill). Skip tests for wording.
4. **Try it once** on a real or scratch task when the change alters what agents do, and read what
   the agent did against what the skill asked.
5. **Hand-off** (poteto-mode). A skill changes nothing the Atlas app runs, so its PR says `Nothing
   to drive:` with the reason.

When in doubt, cut. Keep only text that changes a decision. Say what to do and skip the reason,
unless the rule is confusing without one. Point at the source of truth (types, a README, config)
instead of restating it, and at other skills by path. A workflow you keep repeating that no skill
covers: propose a new skill.

**Reply:** what the skill does, the main design choices, and how you checked it.
