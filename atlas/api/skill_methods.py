"""The /ws methods that read the skills or start a run. `ws` holds each until the first scan of the
shipped skills is done, so one asked for meanwhile waits alone instead of holding up the engine."""

NEED_SKILLS = frozenset(
    {
        "brief.generate",
        "compose.submit",
        "execution.ask",
        "meeting.ask",
        "page.ask",
        "page.suggest",
        "playbook.adopt",
        "playbook.configure",
        "playbook.inspect",
        "playbook.list",
        "playbook.status",
        "routine.run",
        "skill.enable",
        "skill.list",
        "skill.read",
        "skill.remove",
        "starters.today",
        "task.answer",
        "teammate.create",
        "teammate.create_from_template",
        "teammate.kickstart",
        "write_up.tell",
    }
)
