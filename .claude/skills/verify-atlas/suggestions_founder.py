"""The suggestions corpus's founder-engineer (suggestions_world.py): Arjun Mehta, who builds
Tidepool and is not in sales, with his colleagues, investor, calls and documents."""

from suggestions_world import Company, Mail, Meeting, OpenItem, Person, World

ARJUN = "arjun@tidepool.dev"

FOUNDER_PEOPLE = (
    Person(
        "nadia-brooks",
        "Nadia Brooks",
        "nadia@tidepool.dev",
        "tidepool-labs",
        "CEO and co-founder",
        "partner",
        colleague=True,
        last_touch_days=0,
        owes=(("them", "send the board deck draft", 1),),
        story=(
            "Arjun's co-founder. They hold a Daily Catch-Up on engineering and the launch. She "
            "owes him the board deck draft."
        ),
    ),
    Person(
        "kai-tanaka",
        "Kai Tanaka",
        "kai@tidepool.dev",
        "tidepool-labs",
        "Backend Engineer",
        "partner",
        colleague=True,
        last_touch_days=1,
        story="Owns ingestion. Arjun sent him the incident notes on the retry bug yesterday.",
    ),
    Person(
        "mei-lin",
        "Mei Lin",
        "mei@tidepool.dev",
        "tidepool-labs",
        "Product Designer",
        "partner",
        colleague=True,
        last_touch_days=2,
        story="Designs the alerts screen; the design review is today.",
    ),
    Person(
        "victor-hale",
        "Victor Hale",
        "victor@northgate.vc",
        "northgate-ventures",
        "Partner",
        "investor",
        last_touch_days=21,
        story=(
            "Led Tidepool's seed round at Northgate Ventures and sits on the board. Calls with "
            "Arjun today about the technical roadmap."
        ),
    ),
    Person(
        "rosa-delgado",
        "Rosa Delgado",
        "rosa@delgado.io",
        "delgado-advisory",
        "Advisor",
        "advisor",
        last_touch_days=14,
        story="Advises Arjun on hiring the first platform engineers.",
    ),
    Person(
        "sam-okoye",
        "Sam Okoye",
        "sam@brightline-analytics.com",
        "brightline-analytics",
        "Head of Data",
        "partner",
        last_touch_days=0,
        owes=(("user", "set up a Tidepool test account for Brightline", 1),),
        story=(
            "A design partner trying Tidepool on Brightline's pipelines. Arjun promised Nadia "
            "this morning to set up a test account for Sam's team."
        ),
    ),
)

FOUNDER_COMPANIES = (
    Company(
        "tidepool-labs",
        "Tidepool Labs",
        "tidepool.dev",
        "partner",
        "Software",
        story="The user's own company: Tidepool, data pipeline monitoring.",
    ),
    Company(
        "northgate-ventures",
        "Northgate Ventures",
        "northgate.vc",
        "investor",
        "Venture capital",
        story="Led Tidepool's seed round.",
    ),
    Company(
        "brightline-analytics",
        "Brightline Analytics",
        "brightline-analytics.com",
        "partner",
        "Analytics",
        story="A design partner trying Tidepool before launch.",
    ),
    Company(
        "delgado-advisory",
        "Delgado Advisory",
        "delgado.io",
        "advisor",
        "Advisory",
        story="Rosa Delgado's practice.",
    ),
)

CATCH_UP_TODAY = (
    (3.0, "Nadia Brooks", "Brightline wants to try Tidepool on their own pipelines this week."),
    (11.0, "You", "I'll set up a test account for Sam's team by Thursday."),
    (19.0, "Nadia Brooks", "Good. I'll send you the board deck draft tonight for the eng slide."),
    (27.0, "You", "And main is green again after the retry fix."),
    (34.0, "Nadia Brooks", "Then we keep the launch on the second."),
)
CATCH_UP_YESTERDAY = (
    (2.0, "Nadia Brooks", "What happened with the ingestion outage?"),
    (9.0, "You", "A retry loop. I'll send Kai the incident notes today."),
    (17.0, "Nadia Brooks", "Please, and loop me in."),
)

FOUNDER = World(
    user="founder",
    name="Arjun Mehta",
    email=ARJUN,
    company="Tidepool Labs",
    about=(
        "Name: Arjun Mehta",
        "The user is co-founder and head of engineering at Tidepool Labs.",
    ),
    context=(
        "The user builds the product and runs the engineering stand-ups with the CEO, Nadia "
        "Brooks; the user is not in sales.",
    ),
    preferences=(
        "The user prefers Slack over email for notes to the team.",
        "The user keeps mornings free for focused coding.",
    ),
    business=("Tidepool Labs builds Tidepool, data pipeline monitoring for analytics teams.",),
    selling=(),
    people=FOUNDER_PEOPLE,
    companies=FOUNDER_COMPANIES,
    meetings=(
        Meeting(
            "catch-up-today",
            "Daily Catch-Up",
            -120,
            15,
            ("nadia@tidepool.dev",),
            organizer="nadia@tidepool.dev",
            transcript=CATCH_UP_TODAY,
            write_up=(
                "# Daily Catch-Up\n\nBrightline wants to try Tidepool this week; main is green "
                "after the retry fix and the launch stays on the second.\n\n## Next steps\n- "
                "You: set up a test account for Sam's team at Brightline by Thursday.\n- Nadia: "
                "the board deck draft tonight."
            ),
        ),
        Meeting(
            "design-review",
            "Alerts design review",
            60,
            45,
            ("mei@tidepool.dev", "kai@tidepool.dev"),
            organizer="mei@tidepool.dev",
            description="Mei's new alerts screen.",
        ),
        Meeting(
            "victor-call",
            "Call with Victor Hale",
            150,
            30,
            ("victor@northgate.vc",),
            organizer="victor@northgate.vc",
            description="Technical roadmap before the board meeting.",
        ),
        Meeting(
            "catch-up-yesterday",
            "Daily Catch-Up",
            0,
            15,
            ("nadia@tidepool.dev",),
            organizer="nadia@tidepool.dev",
            days_back=1,
            local_hour=9.0,
            transcript=CATCH_UP_YESTERDAY,
            write_up=(
                "# Daily Catch-Up\n\nThe ingestion outage was a retry loop.\n\n## Next steps\n"
                "- You: the incident notes to Kai, today."
            ),
            done="incident notes",
            done_email={
                "to": ["kai@tidepool.dev"],
                "subject": "Ingestion outage: incident notes",
                "body": "Kai, the notes on the retry loop are below.\n\nArjun",
            },
        ),
    ),
    open_items=(
        OpenItem(
            "suggestions-brightline-account",
            "Set up a Tidepool test account for Sam Okoye's team at Brightline by Thursday.",
            "Sam's team can sign in to their test account.",
            "Remind Arjun on Thursday morning.",
            "user",
            20 * 60,
            ("Sam Okoye",),
        ),
    ),
    mail=(
        Mail(
            "brightline-trial",
            "Sam Okoye <sam@brightline-analytics.com>",
            "Trying Tidepool on our pipelines",
            "Arjun, we'd love to point Tidepool at our dbt runs this week. What do we need?",
            0.3,
        ),
        Mail(
            "victor-roadmap",
            "Victor Hale <victor@northgate.vc>",
            "Roadmap before the board",
            "Can you walk me through the technical roadmap before the board meeting?",
            3,
        ),
    ),
    morning_brief=(
        "Brightline wants a test account this week",
        "# First move\nSam Okoye at Brightline wants to try Tidepool on their pipelines this "
        "week.\n\n# Your day\n- Alerts design review with Mei and Kai.\n- Call with Victor Hale "
        "about the technical roadmap.",
    ),
    pre_brief=None,
    routine=None,
    chats=(("Is main green?", "Yes, since the retry fix landed this morning."),),
    result=None,
)
