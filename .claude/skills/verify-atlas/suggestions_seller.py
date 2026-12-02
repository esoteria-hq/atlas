"""The suggestions corpus's seller (suggestions_world.py): Maya Okafor, an account executive at
Lumora, with her Rolodex, calendar, recorded calls, Open items, mail and documents."""

from suggestions_world import Company, Mail, Meeting, OpenItem, Person, World

MAYA = "maya@lumora.io"

SELLER_PEOPLE = (
    Person(
        "dana-whitlock",
        "Dana Whitlock",
        "dana.whitlock@brightwellfoods.com",
        "brightwell-foods",
        "VP Finance",
        "client",
        last_touch_days=2,
        waiting_on_user=True,
        owes=(("user", "send the revised renewal terms with the two-year option", 2),),
        story=(
            "Signs off on Brightwell's renewal. On the pricing call this morning she asked for "
            "revised terms with a two-year option and is waiting on Maya's reply to her email "
            "of two days ago. Whose move: the user's."
        ),
    ),
    Person(
        "raj-patel",
        "Raj Patel",
        "raj.patel@brightwellfoods.com",
        "brightwell-foods",
        "Controller",
        "client",
        last_touch_days=0,
        owes=(("user", "send the SOC 2 Type II report", 1),),
        story=(
            "Runs month-end close at Brightwell and uses Lumora Ledger daily. Maya promised him "
            "the SOC 2 Type II report on this morning's call."
        ),
    ),
    Person(
        "felix-wagner",
        "Felix Wagner",
        "felix.wagner@brightwellfoods.com",
        "brightwell-foods",
        "Procurement Lead",
        "client",
        last_touch_days=0,
        owes=(("them", "send Brightwell's procurement checklist", 3),),
        story="Runs Brightwell's procurement. Promised to send the vendor checklist this week.",
    ),
    Person(
        "elena-marsh",
        "Elena Marsh",
        "elena@kestrellabs.com",
        "kestrel-labs",
        "Head of Finance Operations",
        "prospect",
        last_touch_days=2,
        owes=(("user", "introduce Luis Moreno for the technical review", 1),),
        story=(
            "Champions the Kestrel Labs pilot. Maya sent her the pilot success criteria after "
            "the discovery call two days ago; she still waits on an intro to Luis for the "
            "technical review. The pilot review is today."
        ),
    ),
    Person(
        "tomas-rivera",
        "Tomás Rivera",
        "tomas@kestrellabs.com",
        "kestrel-labs",
        "CFO",
        "prospect",
        last_touch_days=9,
        story="Kestrel's CFO and the pilot's economic buyer. Joins today's pilot review.",
    ),
    Person(
        "priyanka-rao",
        "Priyanka Rao",
        "priyanka.rao@harborandpine.com",
        "harbor-and-pine",
        "Director of Finance",
        "prospect",
        last_touch_days=37,
        owes=(("user", "send a revised quote with the AP automation add-on", -30),),
        story=(
            "Wanted the AP automation add-on priced into the expansion. Maya promised a revised "
            "quote on the October check-in and never sent it; Priyanka has been quiet for five "
            "weeks since."
        ),
    ),
    Person(
        "ben-fischer",
        "Ben Fischer",
        "ben.fischer@harborandpine.com",
        "harbor-and-pine",
        "AP Manager",
        "prospect",
        last_touch_days=37,
        story="Would run the AP automation add-on day to day at Harbor & Pine.",
    ),
    Person(
        "grace-liu",
        "Grace Liu",
        "grace.liu@novaterra.com",
        "novaterra-logistics",
        "VP Operations",
        "prospect",
        last_touch_days=1,
        story=(
            "Introduced by Omar Haddad at Quillfield Partners. Novaterra closes its books across "
            "eleven entities by hand. The intro call is this afternoon, the first meeting."
        ),
    ),
    Person(
        "omar-haddad",
        "Omar Haddad",
        "omar@quillfieldpartners.com",
        "quillfield-partners",
        "Partner Manager",
        "partner",
        last_touch_days=1,
        story="Quillfield resells Lumora. Omar introduced Grace Liu at Novaterra yesterday.",
    ),
    Person(
        "sofia-bennett",
        "Sofia Bennett",
        "sofia@lumora.io",
        "lumora",
        "Sales Manager",
        "partner",
        colleague=True,
        last_touch_days=0,
        story="Maya's manager. Runs the weekly 1:1 and the forecast.",
    ),
    Person(
        "luis-moreno",
        "Luis Moreno",
        "luis@lumora.io",
        "lumora",
        "Solutions Engineer",
        "partner",
        colleague=True,
        last_touch_days=6,
        story="Lumora's solutions engineer; runs technical reviews and security questionnaires.",
    ),
    Person(
        "hannah-cole",
        "Hannah Cole",
        "hannah@lumora.io",
        "lumora",
        "Customer Success Manager",
        "partner",
        colleague=True,
        last_touch_days=3,
        story="Looks after Brightwell Foods after the sale.",
    ),
)

SELLER_COMPANIES = (
    Company(
        "brightwell-foods",
        "Brightwell Foods",
        "brightwellfoods.com",
        "client",
        "Food manufacturing",
        deals=(
            {
                "name": "Brightwell renewal",
                "stage": "negotiating",
                "amount": 84000,
                "currency": "USD",
                # 15 December on the corpus's first run (2026-11-18); counted from the run's
                # day, so the deal stays within Finance's "closing soon" on any run.
                "close_in_days": 27,
                "next_step": "Send revised terms with a two-year option",
                "people": ["people/dana-whitlock", "people/raj-patel"],
            },
        ),
        story="A Lumora Ledger client since 2024. The renewal is in negotiation.",
    ),
    Company(
        "kestrel-labs",
        "Kestrel Labs",
        "kestrellabs.com",
        "prospect",
        "Biotech",
        deals=(
            {
                "name": "Kestrel Labs pilot",
                "stage": "meeting",
                "amount": 36000,
                "currency": "USD",
                "close_in_days": 74,
                "next_step": "Pilot review today; then the technical review with Luis",
                "people": ["people/elena-marsh", "people/tomas-rivera"],
            },
        ),
        story="A 60-day pilot of Lumora Ledger is being scoped.",
    ),
    Company(
        "harbor-and-pine",
        "Harbor & Pine",
        "harborandpine.com",
        "prospect",
        "Furniture retail",
        deals=(
            {
                "name": "Harbor & Pine expansion",
                "stage": "replied",
                "amount": 52000,
                "currency": "USD",
                "next_step": "Revised quote with the AP add-on (overdue)",
                "people": ["people/priyanka-rao", "people/ben-fischer"],
            },
        ),
        story="The expansion went quiet after the October check-in.",
    ),
    Company(
        "novaterra-logistics",
        "Novaterra Logistics",
        "novaterra.com",
        "prospect",
        "Logistics",
        deals=(
            {
                "name": "Novaterra Ledger",
                "stage": "contacted",
                "amount": 60000,
                "currency": "USD",
                "people": ["people/grace-liu"],
            },
        ),
        story="A new prospect from Quillfield; eleven legal entities closed by hand.",
    ),
    Company(
        "quillfield-partners",
        "Quillfield Partners",
        "quillfieldpartners.com",
        "partner",
        "Reseller",
        story="Resells Lumora in the Midwest and refers prospects.",
    ),
    Company(
        "lumora",
        "Lumora",
        "lumora.io",
        "partner",
        "Software",
        story="The user's own company.",
    ),
)

BRIGHTWELL_PRICING = (
    (3.0, "Dana Whitlock", "Thanks for making time. We want to renew, but the price jump is hard."),
    (11.0, "You", "Understood. What would make the renewal work for you this year?"),
    (19.0, "Dana Whitlock", "A two-year option with the first year flat would get this approved."),
    (28.0, "You", "I can do that. I'll send you revised terms with a two-year option by Friday."),
    (37.0, "Raj Patel", "Our auditors also need your SOC 2 Type II report before we sign."),
    (44.0, "You", "I'll send you the SOC 2 Type II report tomorrow, Raj."),
    (52.0, "Felix Wagner", "I'll send you our procurement checklist this week."),
    (61.0, "Dana Whitlock", "If the terms land by Friday we can sign before the fifteenth."),
)
KESTREL_DISCOVERY = (
    (2.0, "Elena Marsh", "We close in nine days and want it in five."),
    (10.0, "You", "That is what the pilot is for. I'll send you the pilot success criteria today."),
    (21.0, "Elena Marsh", "Good. Our IT team will want a technical review first."),
    (30.0, "You", "I'll introduce you to Luis Moreno, our solutions engineer, for that."),
    (41.0, "Elena Marsh", "Tomás will join the pilot review; he signs."),
)
HARBOR_CHECK_IN = (
    (4.0, "Priyanka Rao", "Before we expand we need the AP automation add-on priced in."),
    (12.0, "You", "Fair. I'll send you a revised quote with the AP add-on next week."),
    (20.0, "Ben Fischer", "The add-on is what my team would use every day."),
    (29.0, "Priyanka Rao", "Then send it and we will take it to our CFO."),
)
QUILLFIELD_SYNC = (
    (3.0, "Omar Haddad", "Novaterra Logistics closes eleven entities by hand."),
    (11.0, "Omar Haddad", "I'll introduce you to Grace Liu, their VP Operations, tomorrow."),
    (19.0, "You", "Great. I'll send you the partner deck after we talk."),
)
STAND_UP = (
    (2.0, "Sofia Bennett", "Can you hear me? My audio keeps dropping."),
    (9.0, "You", "Barely. Let's skip today and catch up tomorrow."),
)
SECURITY_REVIEW = (
    (3.0, "Raj Patel", "Our security team finished the questionnaire."),
    (12.0, "Luis Moreno", "Everything passed except data residency, which we answered in writing."),
    (22.0, "Raj Patel", "Then security is cleared for the renewal."),
)

SELLER = World(
    user="seller",
    name="Maya Okafor",
    email=MAYA,
    company="Lumora",
    about=("Name: Maya Okafor", "The user is an account executive at Lumora."),
    context=(
        "The user is closing the Brightwell Foods renewal and the Kestrel Labs pilot this quarter.",
    ),
    preferences=(
        "The user prefers short emails with one clear ask.",
        "The user books outside calls in the afternoon, never before 10 am.",
    ),
    business=(
        "Lumora sells Lumora Ledger, revenue reconciliation software for mid-market finance teams.",
    ),
    selling=(
        ("what_we_sell", "Lumora Ledger, revenue reconciliation for mid-market finance teams"),
        ("who_buys", "Controllers and VPs of Finance at companies of 200 to 2,000 people"),
    ),
    people=SELLER_PEOPLE,
    companies=SELLER_COMPANIES,
    meetings=(
        Meeting(
            "brightwell-pricing",
            "Brightwell renewal: pricing",
            -180,
            30,
            (
                "dana.whitlock@brightwellfoods.com",
                "raj.patel@brightwellfoods.com",
                "felix.wagner@brightwellfoods.com",
            ),
            organizer=MAYA,
            transcript=BRIGHTWELL_PRICING,
            write_up=(
                "# Brightwell renewal: pricing\n\nDana wants to renew but needs a two-year "
                "option with the first year flat. Raj needs the SOC 2 Type II report before "
                "signing; Felix sends the procurement checklist.\n\n## Next steps\n- You: "
                "revised terms with a two-year option, by Friday.\n- You: the SOC 2 Type II "
                "report to Raj, tomorrow.\n- Felix: procurement checklist this week."
            ),
        ),
        Meeting(
            "territory-workshop",
            "Q4 territory planning workshop",
            -15,
            150,
            ("sofia@lumora.io", "luis@lumora.io", "hannah@lumora.io"),
            organizer="sofia@lumora.io",
            description="Carve up the Midwest territory for Q1.",
        ),
        Meeting(
            "kestrel-pilot-review",
            "Kestrel Labs pilot review",
            45,
            30,
            ("elena@kestrellabs.com", "tomas@kestrellabs.com"),
            organizer=MAYA,
            description="Review the pilot plan and success criteria with Elena and Tomás.",
        ),
        Meeting(
            "sofia-one-on-one",
            "1:1 with Sofia",
            135,
            30,
            ("sofia@lumora.io",),
            organizer="sofia@lumora.io",
        ),
        Meeting(
            "novaterra-intro",
            "Novaterra intro call",
            210,
            30,
            ("grace.liu@novaterra.com",),
            organizer=MAYA,
            description="Intro from Omar at Quillfield. Grace's team closes 11 entities by hand.",
        ),
        Meeting(
            "kestrel-discovery",
            "Kestrel Labs discovery",
            0,
            30,
            ("elena@kestrellabs.com",),
            organizer=MAYA,
            days_back=2,
            transcript=KESTREL_DISCOVERY,
            write_up=(
                "# Kestrel Labs discovery\n\nElena wants close cut from nine days to five. "
                "IT needs a technical review before the pilot.\n\n## Next steps\n- You: the "
                "pilot success criteria, today.\n- You: introduce Luis Moreno for the technical "
                "review."
            ),
            done="success criteria",
            done_email={
                "to": ["elena@kestrellabs.com"],
                "subject": "Kestrel pilot: success criteria",
                "body": (
                    "Hi Elena,\n\nThe pilot's success criteria: close in five days, every "
                    "entity reconciled.\n\nMaya"
                ),
            },
        ),
        Meeting(
            "harbor-check-in",
            "Harbor & Pine check-in",
            0,
            30,
            ("priyanka.rao@harborandpine.com", "ben.fischer@harborandpine.com"),
            organizer=MAYA,
            days_back=37,
            transcript=HARBOR_CHECK_IN,
            write_up=(
                "# Harbor & Pine check-in\n\nPriyanka needs the AP automation add-on priced into "
                "the expansion before it goes to their CFO.\n\n## Next steps\n- You: a revised "
                "quote with the AP add-on, next week."
            ),
        ),
        Meeting(
            "quillfield-sync",
            "Quillfield partner sync",
            0,
            30,
            ("omar@quillfieldpartners.com",),
            organizer="omar@quillfieldpartners.com",
            days_back=1,
            transcript=QUILLFIELD_SYNC,
            write_up=(
                "# Quillfield partner sync\n\nOmar refers Novaterra Logistics and will introduce "
                "Grace Liu.\n\n## Next steps\n- Omar: intro to Grace.\n- You: the partner deck."
            ),
        ),
        Meeting(
            "team-stand-up",
            "Team stand-up",
            0,
            15,
            ("sofia@lumora.io", "luis@lumora.io"),
            organizer="sofia@lumora.io",
            days_back=1,
            local_hour=9.5,
            transcript=STAND_UP,
            write_up=(
                "# Team stand-up\n\nThe audio kept dropping; the stand-up was skipped until "
                "tomorrow. Nothing else was discussed."
            ),
        ),
        Meeting(
            "brightwell-security",
            "Brightwell security review",
            0,
            30,
            ("raj.patel@brightwellfoods.com", "luis@lumora.io"),
            organizer=MAYA,
            days_back=7,
            transcript=SECURITY_REVIEW,
            write_up=(
                "# Brightwell security review\n\nBrightwell's questionnaire passed; data "
                "residency was answered in writing. Security is cleared for the renewal."
            ),
        ),
    ),
    open_items=(
        OpenItem(
            "suggestions-dana-terms",
            "Dana Whitlock waits on revised Brightwell renewal terms with a two-year option.",
            "Dana has the revised terms.",
            "Draft the revised terms for Maya.",
            "user",
            120,
            ("Dana Whitlock",),
        ),
        OpenItem(
            "suggestions-harbor-quote",
            "Harbor & Pine's expansion waits on the revised quote with the AP add-on.",
            "Priyanka has the revised quote, or the deal is closed lost.",
            "Ask Maya whether to send the quote or close the deal.",
            "user",
            -2 * 24 * 60,
            ("Priyanka Rao",),
        ),
        OpenItem(
            "suggestions-kestrel-order",
            "Kestrel Labs owes the signed pilot order form.",
            "Kestrel's signed order form is in.",
            "Look for the signed order form after the pilot review.",
            "them",
            24 * 60,
            ("Elena Marsh", "Tomás Rivera"),
        ),
    ),
    mail=(
        Mail(
            "dana-terms",
            "Dana Whitlock <dana.whitlock@brightwellfoods.com>",
            "Brightwell renewal terms",
            "Maya, can you send revised terms with a two-year option? We'd like to sign before "
            "the fifteenth.",
            2,
        ),
        Mail(
            "grace-intro",
            "Omar Haddad <omar@quillfieldpartners.com>",
            "Intro: Grace Liu at Novaterra",
            "Maya, meet Grace, VP Operations at Novaterra Logistics. Grace, Maya can help with "
            "your close.",
            1,
        ),
        Mail(
            "priyanka-addon",
            "Priyanka Rao <priyanka.rao@harborandpine.com>",
            "AP add-on pricing",
            "Hi Maya, any update on the quote with the AP add-on?",
            33,
        ),
    ),
    morning_brief=(
        "Dana is waiting on your renewal terms",
        "# First move\nSend Dana Whitlock the revised Brightwell terms: she asked two days ago and "
        "wants to sign before the 15th.\n\n# Your day\n- Kestrel Labs pilot review with Elena "
        "and Tomás.\n- 1:1 with Sofia.\n- Novaterra intro call with Grace Liu, a first meeting."
        "\n\n# Gone quiet\nHarbor & Pine: five weeks since Priyanka asked for the AP add-on "
        "quote.",
    ),
    pre_brief=(
        "kestrel-pilot-review",
        "Pre-meeting brief: Kestrel Labs pilot review",
        "# Kestrel Labs pilot review\n\nElena Marsh (champion) and Tomás Rivera (CFO, signs). "
        "You sent the success criteria two days ago; the intro to Luis for the technical review "
        "is still open.\n\n# Goal\nAgree the pilot's start date and get the order form signed.",
    ),
    routine=(
        "Weekly pipeline check",
        "Every Monday, read my open deals and tell me which have no next step.",
        "0 9 * * 1",
        "Weekly pipeline check.md",
        "# Weekly pipeline check\n\nHarbor & Pine expansion: no reply in five weeks, the quote "
        "is overdue. Novaterra Ledger: first call this week. Brightwell renewal: terms owed to "
        "Dana.\n",
    ),
    chats=(
        ("Who signs Brightwell's renewal?", "Dana Whitlock, their VP Finance."),
        ("What did Raj ask for on the pricing call?", "The SOC 2 Type II report, before signing."),
    ),
    result=(
        "Novaterra is hiring two controllers",
        "Novaterra Logistics posted two controller roles this week, a sign the manual close "
        "hurts. Grace Liu leads operations there.",
    ),
    cards=(
        (
            "email.send",
            "Email to dana.whitlock@brightwellfoods.com: Brightwell renewal: revised terms",
            {
                "to": ["dana.whitlock@brightwellfoods.com"],
                "cc": [],
                "bcc": [],
                "subject": "Brightwell renewal: revised terms",
                "body": (
                    "Hi Dana,\n\nHere are the revised terms with a two-year option, the first "
                    "year flat.\n\nMaya"
                ),
                "attachments": [],
            },
        ),
        (
            "email.send",
            "Email to raj.patel@brightwellfoods.com: SOC 2 Type II report",
            {
                "to": ["raj.patel@brightwellfoods.com"],
                "cc": [],
                "bcc": [],
                "subject": "SOC 2 Type II report",
                "body": "Hi Raj,\n\nAs promised, our SOC 2 Type II report.\n\nMaya",
                "attachments": [],
            },
        ),
    ),
)
