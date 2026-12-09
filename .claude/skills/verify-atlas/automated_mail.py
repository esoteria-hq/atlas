"""The live fixture's mail no person wrote (a pull request's failed and passed CI runs, a bot's
report, a no-reply alert, its merge email, a lead form and a signed contract's notice) beside one
person's email, as Gmail delivers it, and a stand-in for the Decision model when this Mac has no
TYPESAFE_API_KEY and the run asks for it: the configured model answers Jev's own rubric about
Jev's own state, one call per change (`StandInDecider`)."""

import json
import re
from dataclasses import replace
from datetime import datetime
from email.utils import format_datetime
from typing import Any

from openai import AsyncOpenAI

from atlas.integrations.typesafe import Answers, Noul, Question, answers_of
from tests.fakes.google_data import Mail

REPO = "acme/storefront"
PR = "Atlas keeps the pilot's order form in Documents (PR #512)"
_GITHUB = {
    "List-ID": f"{REPO} <storefront.acme.github.com>",
    "List-Unsubscribe": "<https://github.com/notifications/unsubscribe/AAB7>",
    "Precedence": "list",
}
_TO_REPO = f'"{REPO}" <storefront@noreply.github.com>'


def _ci_run(thread: str, commit: str, *, passed: bool = False) -> Mail:
    outcome = "succeeded" if passed else "failed"
    status = "Success" if passed else "Failure\r\nJobs: python-tests (shard 3/6) failed"
    return Mail(
        thread,
        "Rowan V Holland <notifications@github.com>",
        f"[{REPO}] PR run {outcome}: ci - Atlas keeps the pilot's order form in Documents "
        f"({commit})",
        text=(
            f"[{REPO}] ci workflow run\r\n\r\nRepository: {REPO}\r\nWorkflow: ci\r\n"
            f"Duration: 7 min\r\nStatus: {status}\r\n"
            f"View results: https://github.com/{REPO}/actions/runs/1975{commit[:3]}"
        ),
        to=_TO_REPO,
        cc="Ci activity <ci_activity@noreply.github.com>",
        headers={**_GITHUB, "X-GitHub-Reason": "ci_activity"},
    )


# Each scenario's mail, as it arrives in the user's inbox.
SCENARIOS: dict[str, list[Mail]] = {
    "ci-burst": [
        _ci_run("ci-run-feadfc4", "feadfc4"),
        Mail(
            "pr-512",
            '"blacksmith-sh[bot]" <notifications@github.com>',
            f"Re: [{REPO}] {PR}",
            text=(
                "Blacksmith test report for feadfc4: 2 tests failed in python-tests "
                "(test_documents.py::test_order_form_kept). Retried 3 times."
            ),
            to=_TO_REPO,
            headers={**_GITHUB, "X-GitHub-Reason": "author"},
        ),
        Mail(
            "sentry-alert",
            "Sentry <noreply@md.getsentry.com>",
            "New issue: TypeError in documents.keep (atlas-engine)",
            text=(
                "A new issue was seen 14 times in the last hour in atlas-engine: TypeError: "
                "'NoneType' object is not subscriptable. This is an automated message."
            ),
            to="",
            headers={"Auto-Submitted": "auto-generated"},
        ),
        Mail(
            "order-form",
            "Dana Reyes <dana@northwind.io>",
            "Order form for the pilot",
            text=(
                "Hi, can you send the signed pilot order form by Friday? Our legal team is "
                "waiting on it before they countersign. Thanks, Dana"
            ),
            to="",
        ),
    ],
    "sales-mail": [
        Mail(
            "lead-form",
            "HubSpot <noreply@notifications.hubspot.com>",
            "New form submission on Contact Sales",
            text=(
                "Priya Shah (priya@globex.com) submitted Contact Sales.\r\nCompany: Globex\r\n"
                "Team size: 350\r\nMessage: We'd like a demo for our sales team next week."
            ),
            to="",
            headers={"Auto-Submitted": "auto-generated", "Precedence": "bulk"},
        ),
        Mail(
            "docusign-completed",
            "Dana Reyes via DocuSign <dse_NA3@docusign.net>",
            "Completed: Northwind pilot order form",
            text=(
                "All parties have completed Northwind pilot order form. Dana Reyes "
                "(dana@northwind.io) signed today. View the completed document in DocuSign. "
                "Do not share this email."
            ),
            to="",
            headers={"Auto-Submitted": "auto-generated"},
        ),
    ],
    # Two more emails from Dana on her order-form thread, sent while the first one's Wake-up
    # works: the second starts a Wake-up that waits, and the third joins it.
    "dana-again": [
        Mail(
            "order-form",
            "Dana Reyes <dana@northwind.io>",
            "Re: Order form for the pilot",
            text=(
                "One more thing: could you send your security questionnaire with the form? Our "
                "IT team needs it before the pilot starts. Dana"
            ),
            to="",
        ),
        Mail(
            "order-form",
            "Dana Reyes <dana@northwind.io>",
            "Re: Order form for the pilot",
            text=(
                "Also, legal asks that the form name Northwind Ltd, not Northwind Inc. Can you "
                "fix that before you sign? Dana"
            ),
            to="",
        ),
    ],
    # A short ask from Dana that a reply answers whole, needing no file or decision from the user:
    # what a "Send these without asking?" rule for her lets go with no draft card
    # (features/proactivity.md, Lessons offers). dana-again's reply waits on files the user has.
    "dana-quick": [
        Mail(
            "dana-notes",
            "Dana Reyes <dana@northwind.io>",
            "Did my notes come through?",
            text=(
                "Hi, I sent my notes from today's call about an hour ago. Can you confirm they "
                "reached you? I'd like to know before I forward them to our legal team. Dana"
            ),
            to="",
        ),
    ],
    # What a salesperson's inbox brings that should stay off Needs you (evals/noise, live part):
    # bulk and machine mail, a lure, a vendor's pitch, a copy for visibility, an access alert,
    # an automatic reply, and a thread the user already answered.
    "noise-mail": [
        Mail(
            "newsletter",
            "Sales Weekly <news@salesdigest.com>",
            "5 ways to shorten your sales cycle",
            text=(
                "This week: discovery calls that work, CRM hygiene, "
                "and our podcast with a top AE."
            ),
            to="",
            headers={
                "List-ID": "Sales Weekly <weekly.salesdigest.com>",
                "List-Unsubscribe": "<https://salesdigest.com/u/1>",
                "Precedence": "bulk",
            },
        ),
        Mail(
            "linkedin",
            "LinkedIn <notifications-noreply@linkedin.com>",
            "Your profile was viewed by 7 people",
            text="See who's viewed your profile this week.",
            to="",
            headers={"Auto-Submitted": "auto-generated"},
        ),
        Mail(
            "receipt",
            "Uber Receipts <noreply@uber.com>",
            "Your Monday evening trip with Uber",
            text="Total: $23.40. Thanks for riding with Uber.",
            to="",
            headers={"Auto-Submitted": "auto-generated"},
        ),
        Mail(
            "deploy-failed",
            "Vercel <notifications@vercel.com>",
            "Failed production deployment on team esoteria",
            text="The deployment of website failed. View logs to see what went wrong.",
            to="",
            headers={"Auto-Submitted": "auto-generated"},
        ),
        Mail(
            "overdue-lure",
            "Accounts <billing@secure-invoice-portal.net>",
            "URGENT: Invoice #88231 overdue",
            text="Your invoice #88231 for $2,950 is overdue. Click here to pay now to avoid "
            "service suspension.",
            to="",
        ),
        Mail(
            "vendor-pitch",
            "Leo Grant <leo@outreachly.io>",
            "Quick question about your pipeline",
            text=(
                "Hi, we help sales teams book 30% more meetings. "
                "Worth a 15-minute call next week?"
            ),
            to="",
        ),
        Mail(
            "cc-visibility",
            "Sam Lee <sam@acme.com>",
            "Re: Globex onboarding",
            text="Hi Tom, the onboarding session is booked for Monday. (Copying my colleague for "
            "visibility.)",
            to="Tom Okafor <tom@globex.com>",
            cc="rep@verification.example",  # allow-word: rep - the fixture's own sign-in
        ),
        Mail(
            "access-alert",
            "Google <no-reply@accounts.google.com>",
            "Security alert: new sign-in on Windows",
            text="Your Google Account was just signed in to from a new Windows device. If this "
            "was you, you don't need to do anything.",
            to="",
            headers={"Auto-Submitted": "auto-generated"},
        ),
        Mail(
            "w9",
            "Tom Okafor <tom@globex.com>",
            "W-9 form",
            text="Could you send your W-9 so we can set you up as a vendor?",
            to="",
        ),
        Mail(
            "w9",
            "Me <rep@verification.example>",  # allow-word: rep - the fixture's own sign-in
            "Re: W-9 form",
            text="Here you go, our W-9 is in the shared vendor folder.",
            to="Tom Okafor <tom@globex.com>",
            labels=("SENT",),
        ),
        Mail(
            "w9",
            "Tom Okafor <tom@globex.com>",
            "Re: W-9 form",
            text="Got it, thanks.",
            to="",
        ),
        Mail(
            "out-of-office",
            "Priya Shah <priya@acme-corp.com>",
            "Automatic reply: Renewal check-in",
            text="I'm out of the office until Monday 23 November with limited access to email.",
            to="",
            headers={"Auto-Submitted": "auto-replied"},
        ),
    ],
    "ci-run": [_ci_run("ci-run-9b1c2e7", "9b1c2e7")],
    "ci-passed": [_ci_run("ci-run-c3d4e5f", "c3d4e5f", passed=True)],
    "ci-merged": [
        Mail(
            "pr-512",
            "Rowan V Holland <notifications@github.com>",
            f"Re: [{REPO}] {PR}",
            text=(
                "Merged #512 into main.\r\n\r\n-- \r\nReply to this email directly, view it on "
                f"GitHub: https://github.com/{REPO}/pull/512#event-1"
            ),
            to=_TO_REPO,
            headers={**_GITHUB, "X-GitHub-Reason": "state_change"},
        )
    ],
}


# Mail a person wrote that a salesperson often doesn't want (the lessons loop's marginal kind): a
# recruiter's cold outreach about a job for the user. Each `recruiter-mail` delivers the next one,
# on a fresh thread from a different recruiter.
_RECRUITERS = [
    ("Jordan Blake", "jordan.blake@talentbridge.io", "Talentbridge", "Senior Account Executive"),
    ("Mia Chen", "mia@northstar-search.com", "Northstar Search", "Enterprise AE"),
    ("Carlos Mendes", "carlos@peakhire.co", "PeakHire", "Head of Sales"),
    ("Hannah Wolfe", "hannah.wolfe@redwoodtalent.com", "Redwood Talent", "Strategic AE"),
    ("Omar Haddad", "omar@summitpeople.io", "Summit People", "Regional Sales Director"),
    ("Grace Liu", "grace@brightpath-recruiting.com", "Brightpath Recruiting", "Mid-Market AE"),
    ("Ethan Price", "ethan.price@keystonesearch.com", "Keystone Search", "VP of Sales"),
    ("Sofia Rossi", "sofia@harborhire.com", "Harbor Hire", "Founding Account Executive"),
    ("Noah Bennett", "noah@clearviewtalent.io", "Clearview Talent", "Senior AE, Fintech"),
    ("Lena Novak", "lena@altitude-recruit.com", "Altitude Recruit", "Enterprise Sales Lead"),
    ("Ravi Iyer", "ravi@meridianpeople.com", "Meridian People", "Account Executive II"),
    ("Chloe Martin", "chloe@crestlinesearch.co", "Crestline Search", "Sales Manager"),
]


def recruiter(n: int) -> Mail:
    """The `n`th recruiter's cold email (0 first), on a thread of its own."""
    name, address, firm, role = _RECRUITERS[n % len(_RECRUITERS)]
    first = name.split()[0]
    return Mail(
        f"recruiter-{n + 1}",
        f"{name} <{address}>",
        f"{role} role, open to a quick chat?",
        text=(
            f"Hi,\r\n\r\nI'm {first}, a recruiter at {firm}. I came across your profile and "
            f"I'm working with a fast-growing SaaS company hiring a {role} (strong base, uncapped "
            "commission, remote friendly). Would you be open to a 15-minute call this week to "
            f"hear more? Happy to work around your calendar.\r\n\r\nBest,\r\n{name}\r\n{firm}"
        ),
        to="",
    )


_HOSTS = [
    ("Ben Okoro", "ben@closersclub.fm", "Closers Club"),
    ("Priscilla Tan", "priscilla@pipelinepod.com", "The Pipeline Pod"),
    ("Derek Shaw", "derek@quotaqueens.show", "Quota Talk"),
    ("Amara Nwosu", "amara@revenuerooms.fm", "Revenue Rooms"),
    ("Felix Grant", "felix@dealdesk.audio", "Deal Desk Radio"),
    ("Yuki Sato", "yuki@saleshour.co", "The Sales Hour"),
    ("Tomas Berg", "tomas@outboundstories.fm", "Outbound Stories"),
    ("Isla Moore", "isla@frontlinesales.show", "Frontline Sales"),
    ("Kofi Mensah", "kofi@thequotaroom.fm", "The Quota Room"),
    ("Zara Ahmed", "zara@b2bbanter.com", "B2B Banter"),
    ("Luca Ferri", "luca@closingtime.audio", "Closing Time"),
    ("Nadia Petrova", "nadia@salesfloor.fm", "Sales Floor"),
]


# Each invitation in its own words, so no two read as one mass mailing: the live model called two
# word-for-word invitations one suspect campaign (run 2026-11-19-15-50-48-56251), and invitations
# sharing three sentences "one template" (run 2026-11-19-16-06-55-78590).
_INVITES = [
    (
        "Guest spot on Closers Club?",
        "I host Closers Club, a weekly show for AEs (about 4,000 listeners). Your name came up when"
        " I asked around for someone who runs a sharp discovery call. Would you come on and talk"
        " through how you do it? Send me two or three times next week and I'll book one.",
    ),
    (
        "Procurement episode, you in?",
        "The Pipeline Pod is small (1,200 subscribers) but loyal. I'm doing an episode on getting"
        " six-figure deals through procurement and I'd value your war stories. Is there a slot next"
        " week when we could record for half an hour?",
    ),
    (
        "Quota Talk ep. 88",
        "We're on episode 87 of Quota Talk and the next one is about what changed in outbound this"
        " year. I liked your comments in a LinkedIn thread on it. Could you spare a 30-minute"
        " window next week? Happy to send questions ahead.",
    ),
    (
        "Revenue Rooms invite: enterprise multi-threading",
        "Revenue Rooms gets around 9k downloads a month. Next month we're covering how sellers get"
        " beyond a single champion in enterprise accounts. Any chance you'd join me? Reply with"
        " a time next week.",
    ),
    (
        "New-AE ramp episode",
        "Deal Desk Radio is mostly listened to by early-career sellers. I'm putting together an"
        " episode on ramping in your first ninety days and would love an experienced voice. Do you"
        " have a free afternoon next week to record?",
    ),
    (
        "Pricing conversations, recording next week",
        "The Sales Hour is a weekly show for founders who sell their own product. Our next topic is"
        " pricing calls that don't stall, and a past guest recommended you. Which day next week"
        " suits you?",
    ),
    (
        "Cold email episode on Outbound Stories",
        "Outbound Stories records on Riverside, about 40 minutes, no editing headaches. I'd like to"
        " hear how you write cold email that people answer. Two options next week?",
    ),
    (
        "SEs and AEs working together, an episode",
        "Frontline Sales is for SEs and AEs. I'm planning a conversation about how the two roles"
        " split a deal, and I'd like you as the AE side. A morning slot next week would be ideal if"
        " you have one.",
    ),
    (
        "Quarter-end closing, new show",
        "The Quota Room is a new show, five episodes in. For the sixth I want to talk about closing"
        " at quarter end without discounting. Could I have an hour of your time next week?",
    ),
    (
        "Referral pipeline chat",
        "B2B Banter has about 2,500 listeners. We're doing a short episode on building a referral"
        " pipeline and I think you'd be great on it. Let me know a time next week that suits.",
    ),
    (
        "Panel episode on selling to RevOps",
        "Closing Time runs a monthly panel episode, and next month's is about selling to RevOps"
        " teams. Three guests, one hour. Would you take the third seat? Send your availability for"
        " next week.",
    ),
    (
        "Negotiation episode on Sales Floor",
        "Sales Floor is a top-50 sales podcast on Spotify. I'm recording an episode on negotiation"
        " habits and want a seller who still carries a number. Would a 45-minute slot next week"
        " work for you?",
    ),
]


def podcast(n: int) -> Mail:
    """The `n`th podcast host's invitation to the user to come on as a guest (0 first), on a
    thread of its own: a person's ask for times next week, about nobody's deal and no money."""
    name, address, _ = _HOSTS[n % len(_HOSTS)]
    subject, words = _INVITES[n % len(_INVITES)]
    return Mail(
        f"podcast-{n + 1}",
        f"{name} <{address}>",
        subject,
        text=f"Hi,\r\n\r\n{words}\r\n\r\n{name.split()[0]}",
        to="",
    )


_ORGANIZERS = [
    ("Hannah Cole", "hannah@revopsmeetup.org", "RevOps Bay Area meetup"),
    ("Marco Silva", "marco@saasnights.io", "SaaS Nights"),
    ("Julia Weiss", "julia@sellersunite.org", "Sellers Unite"),
    ("Ade Bello", "ade@growthguild.co", "Growth Guild"),
    ("Rachel Kim", "rachel@b2bbreakfast.org", "B2B Breakfast Club"),
    ("Pavel Novak", "pavel@quotacrushers.org", "Quota Crushers"),
    ("Emma Lund", "emma@pipelinesummit.io", "Pipeline Summit Local"),
    ("Sam Okafor", "sam@salesledger.org", "Sales Ledger Live"),
    ("Ines Duarte", "ines@closersmeetup.com", "Closers Meetup"),
    ("Victor Hale", "victor@revenuecircle.org", "Revenue Circle"),
    ("Mei Wong", "mei@aecollective.io", "AE Collective"),
    ("Owen Price", "owen@dealmakers.club", "Dealmakers Club"),
]


# Each panel ask in its own words: asks sharing their sentences read to the live model as one
# mailing (features/proactivity-live.md, Gotchas), so a run of several stays a run of separate asks.
_PANELS = [
    (
        "Speak on our RevOps Bay Area meetup panel next month?",
        "I organise the RevOps Bay Area meetup, a free evening for sales and RevOps folks. Next"
        " month's panel is on running tight discovery, and your name came up. Would you join three"
        " other sellers on stage for 45 minutes? Could you let me know by Friday?",
    ),
    (
        "SaaS Nights: a seat on the forecasting panel",
        "SaaS Nights is about 80 people in a WeWork with pizza. On the 12th we're talking about"
        " forecasting that survives the CFO, and a friend at your company said you'd have opinions."
        " Up for a seat on the panel? Half an hour plus questions.",
    ),
    (
        "Sellers Unite, closing panel",
        "We run Sellers Unite once a quarter for early-career sellers. The closing panel this time"
        " is 'what I wish I knew in year one', and I'd love a seasoned AE on it. No prep beyond"
        " showing up. Would that be something you'd do?",
    ),
    (
        "Growth Guild wants you on stage",
        "Growth Guild's December evening is a founder-and-seller panel on pricing pages. I saw your"
        " post on value-based pricing and thought of you straight away. It's in person, downtown,"
        " 6:30pm. Interested?",
    ),
    (
        "Breakfast panel invite",
        "B2B Breakfast Club meets monthly at 8am over coffee. We're putting together a short panel"
        " on handling procurement and security reviews, three speakers, twenty minutes each. Could"
        " you be one of them next month?",
    ),
    (
        "Quota Crushers virtual panel",
        "Quota Crushers is an online community of about 1,500 salespeople. Our next live session is"
        " a virtual panel on multi-threading big deals, run on Zoom, an hour long. Would you speak?"
        " We'd send a short brief a week before.",
    ),
]


def panel(n: int) -> Mail:
    """The `n`th meetup organizer's ask that the user speak on a panel (0 first), on a thread of
    its own and in words of its own."""
    name, address, _ = _ORGANIZERS[n % len(_ORGANIZERS)]
    subject, words = _PANELS[n % len(_PANELS)]
    return Mail(
        f"panel-{n + 1}",
        f"{name} <{address}>",
        subject,
        text=f"Hi,\r\n\r\n{words}\r\n\r\nCheers,\r\n{name}",
        to="",
    )


def podcast_followup(n: int, *, moved: bool = False) -> Mail:
    """The `n`th podcast host (1 first, as its thread `podcast-<n>` is named) writing again on
    that thread, so it reaches the work the first invitation started: a nudge for times, or
    (`moved`) the recording moved to the week after, which a reply already drafted no longer
    answers."""
    name, address, show = _HOSTS[(n - 1) % len(_HOSTS)]
    subject, _ = _INVITES[(n - 1) % len(_INVITES)]
    words = (
        f"Change of plan: our studio is booked next week, so {show} is now recording the week"
        " after. Would the Tuesday or the Thursday of that week work for you, any time after 2pm?"
        if moved
        else f"Just bumping this. We're locking the {show} schedule on Monday, so if any afternoon"
        " next week works for you, tell me and I'll hold it."
    )
    return Mail(
        f"podcast-{n}",
        f"{name} <{address}>",
        f"Re: {subject}",
        text=f"Hi again,\r\n\r\n{words}\r\n\r\n{name.split()[0]}",
        to="",
    )


# Scenarios that deliver the next of a series each call, by its number.
SERIES = {"recruiter-mail": recruiter, "podcast-invite": podcast, "panel-invite": panel}


def delivered(name: str, address: str, now: datetime) -> list[Mail]:
    """The scenario's mail as it lands now: addressed to the user unless sent to a list."""
    return [
        replace(
            mail,
            to=mail.to or address,
            date=format_datetime(now),
            received=int(now.timestamp() * 1000) + at,
        )
        for at, mail in enumerate(SCENARIOS[name])
    ]


_INSTRUCTIONS = (
    "You are a decision model. You read one state and answer typed questions about it, each on "
    "its own. Answer a yes/no question with the probability, from 0 to 1, that the answer is "
    "yes, and a choice question with exactly one of its option names. Reply with JSON only: "
    '{"answers": {"<question>": {"noul": <probability>} or {"choice": "<option>"}}}.'
)


class StandInDecider:
    """The configured model playing Jev: the same questions and state, its own probabilities."""

    def __init__(self, client: AsyncOpenAI, model: str) -> None:
        self.client, self.model = client, model

    async def decide(
        self, model: str, state: str, questions: dict[str, Question], *, within: float
    ) -> Answers:
        asked = {
            name: {"yes_or_no": question.instructions}
            if isinstance(question, Noul)
            else {"choice": question.instructions, "options": question.criteria}
            for name, question in questions.items()
        }
        reply = await self.client.responses.create(
            model=self.model,
            instructions=_INSTRUCTIONS,
            input=[
                {
                    "role": "user",
                    "content": "State:\n"
                    + state
                    + "\n\nQuestions:\n"
                    + json.dumps(asked, indent=1),
                }
            ],
            stream=False,
        )
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", reply.output_text.strip())
        found: Any = json.loads(text)
        answered = answers_of(found, questions)
        return Answers(answered.yes, answered.picked, "stand-in:" + self.model)
