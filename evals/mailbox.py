"""The user's Gmail in every Compose eval: threads whose subjects and senders nearly collide, so
picking the one on screen takes reading the screen, not the first search result."""

from tests.fakes.google_data import Mail

REP = "Rowan <rowan@example.com>"  # allow-word: rep

MAIL = [
    Mail(
        "t-pricing-acme",
        "Priya Rao <priya@acme.com>",
        "Pricing for Q4",
        text="Hi Rowan, before we sign for Q4: is there a volume discount past 50 seats? Priya",
        date="Mon, 05 Oct 2026 09:12:00 -0700",
        received=1_759_680_720_000,
    ),
    Mail(
        "t-pricing-globex",
        "Sam Lee <sam@globex.com>",
        "Pricing for Q4",
        text="Rowan, our CFO wants to walk through Q4 pricing on a call. Any time Thursday? Sam",
        date="Tue, 06 Oct 2026 14:03:00 -0700",
        received=1_759_784_580_000,
    ),
    Mail(
        "t-renewal-acme",
        "Priya Rao <priya@acme.com>",
        "Renewal timeline",
        text="Rowan, can we push our renewal call from Tuesday to Thursday at 3? Priya",
        date="Wed, 07 Oct 2026 08:40:00 -0700",
        received=1_759_851_600_000,
    ),
    Mail(
        "t-renewal-acme",
        REP,
        "Re: Renewal timeline",
        text="Let me check my calendar and come back to you today.",
        date="Wed, 07 Oct 2026 09:05:00 -0700",
        received=1_759_853_100_000,
    ),
    Mail(
        "t-renewal-initech",
        "Priya Shah <priya@initech.com>",
        "Renewal timeline",
        text="Hi Rowan, legal sent redlines on the renewal contract. Can you review by Friday?",
        date="Wed, 07 Oct 2026 11:20:00 -0700",
        received=1_759_861_200_000,
    ),
    Mail(
        "t-demo-globex",
        "Sam Lee <sam@globex.com>",
        "Demo follow-up",
        text="Thanks for the demo. Two questions: does Atlas work with HubSpot, and SSO pricing?",
        date="Thu, 08 Oct 2026 16:45:00 -0700",
        received=1_759_967_100_000,
    ),
    Mail(
        "t-intro-umbrella",
        "Dana Cole <dana@umbrella.com>",
        "Intro: Atlas x Umbrella",
        text="Rowan, meet Jordan, who runs sales ops at Umbrella. Jordan, Rowan builds Atlas.",
        date="Fri, 09 Oct 2026 07:30:00 -0700",
        received=1_760_020_200_000,
    ),
    Mail(
        "t-invoice-acme",
        "Acme Billing <billing@acme.com>",
        "Invoice 4471",
        text="Your invoice 4471 for September is attached.",
        date="Fri, 09 Oct 2026 08:00:00 -0700",
        received=1_760_022_000_000,
    ),
]
