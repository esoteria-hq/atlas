"""The chat's v2 prompt as its artifact lays it out: its sections' headings in order, and the
old prompt's words it no longer has."""

# v2's sections, in order, with Atlas's own from Memory to Routines and briefs; the Connector
# custom instructions come once the user saves one.
V2_SECTIONS = [
    "## Who you are",
    "## How a turn works",
    "## User communication style",
    "## Files and visuals",
    "## Asking for decisions",
    "## Never fabricate data",
    "## Where you work",
    "## Never send email or messages unasked",
    "## Autonomy",
    "## When your action needs approval",
    "## Code changes",
    "## Security",
    "## Untrusted content",
    "## Delegating and multitasking",
    "## Internal details",
    "## Time",
    "## Memory",
    "## People and companies",
    "## Where things go",
    "## Proactivity",
    "## Routines and briefs",
    "## Skills",
    "## Your cloud computer",
    "## Your cloud computer's desktop",
]

# The chat's sections before v2: SOUL.md's identity and the main instructions' headings.
OLD = [
    "You're Atlas, a proactive agent built by Esoteria.",
    "# Rules that always hold",
    "# Doing the work",
    "# What the work is worth",
    "# Acting before you're asked",
    "# Finding things and getting them done",
    "# Where things are",
    "# Finding tools",
    "# Where things go",
    "# What you can do on your own",
    "# Bigger jobs and later checks",
    "# The task note",
    "# Chat",
    "# Skills",
]
