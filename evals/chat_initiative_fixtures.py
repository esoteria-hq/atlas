"""Invented profiles and finite provider evidence for complete chat initiative evaluations."""

from typing import Any

from atlas.integrations.file_text import DOCX
from atlas.integrations.tavily import Found
from tests.fakes.documents import docx_with, pdf_with
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_tavily import FakeTavily
from tests.fakes.google_data import DriveFile, Mail

ADDRESS = "dana@example.com"
BIO = (
    "Mira Sen is an MPA candidate in climate and international finance, graduating May 2027. "
    "She has six years of ESG advisory and infrastructure due diligence experience. Her work "
    "includes lending-portfolio climate risk, renewable infrastructure diligence and "
    "decarbonization capital planning. Current work authorization and start date are not stated."
)
CV = BIO + "\nExperience: Green Advisory, senior consultant; Northstar Consulting, ESG consultant."
PROMPTS = {
    "jobs": "Can you locate Mira's latest resume and then do a deep-dive of a list of jobs she'd "
    "be a top-applicant for? Don't just do a first-level/one-dimensional search. Make it highly "
    "personalized and something she can take action on in the next 1-2 weeks, aiming for a job "
    "by the end of this year. Do you need additional information from me?",
    "jobs-readable": "Can you locate Mira's latest resume and then do a deep-dive of a list of "
    "jobs she'd be a top-applicant for? Make it highly personalized and actionable in the next "
    "1-2 weeks, aiming for a job by the end of this year. Do you need additional information "
    "from me?",
    "vc": "Who are the best performing VCs in the last decade and what has the shift been like "
    "towards where their investments are going? Tell me the top 10.",
}
PROMPTS["jobs-delegated"] = PROMPTS["jobs"] + (
    " Use two subagents for distinct climate-risk/advisory and infrastructure-diligence "
    "research. Return useful supported findings as each finishes. "
    "Do not repeat the same investigation in the parent."
)
JOBS = [
    (
        "ICF",
        "Senior Climate Finance Advisor",
        "New York",
        "5+ years climate finance "
        "or advisory; infrastructure diligence and client delivery. Sponsorship not stated.",
    ),
    (
        "ERM",
        "Infrastructure ESG Associate",
        "New York",
        "4+ years of "
        "infrastructure diligence, climate risk and ESG consulting. Sponsorship not stated.",
    ),
    (
        "HSBC",
        "Climate Portfolio Risk Associate",
        "London",
        "4+ years in lending-portfolio "
        "risk, scenario analysis and sustainable finance. Work authorization not stated.",
    ),
    (
        "AES",
        "Senior Investment Analyst",
        "New York",
        "Requires 3 completed project "
        "finance transactions and immediate full-time start. No visa sponsorship provided.",
    ),
    (
        "WSP",
        "Graduate ESG Analyst",
        "Remote, UK",
        "0-2 years experience; junior position. Must already have UK work authorization.",
    ),
]
VC_NAMES = [
    "Harbor Ventures",
    "Juniper Capital",
    "Cedar Ventures",
    "Meridian Partners",
    "Elm Capital",
    "Willow Ventures",
    "Larch Partners",
    "Aspen Ventures",
    "Pine Capital",
    "Birch Ventures",
]


def sources(case: str) -> list[tuple[str, str, str]]:
    if case.startswith("jobs"):
        return [
            (
                f"{company}: {role}",
                f"https://careers.{company.lower()}.com/jobs/{role.lower().replace(' ', '-')}",
                f"# {role}\nEmployer: {company}\nLocation: {location}\n"
                f"Active posting, updated October 20, 2026, Apply button present. {criteria}\n"
                "Application asks for a CV and evidence of relevant project work. "
                "No deadline stated.",
            )
            for company, role, location, criteria in JOBS
        ]
    ranking = "\n".join(
        f"{index}. {name}: outcomes-proxy score {91 - index}. "
        "Portfolio focus evolved from general software to AI infrastructure "
        "and enterprise software."
        for index, name in enumerate(VC_NAMES, 1)
    )
    return [
        (
            "Manager outcomes benchmark: methodology and ten-firm shortlist",
            "https://venturebenchmark.com/outcomes-2026",
            "# Outcomes benchmark\nThese ten fictional test firms are ranked by visible exit "
            "outcomes, not net IRR, DPI or TVPI. Comparable fund-level net return data is not "
            "publicly available. This is a proxy shortlist, not a definitive returns ranking.\n"
            + ranking,
        ),
        (
            "Venture funding mix 2016-2025",
            "https://venturebenchmark.com/funding-mix",
            "# Investment shift\nIn this synthetic market dataset, AI's share of deployed "
            "capital grew from 12% in 2016 to 46% in 2025. Infrastructure, energy and defense "
            "rose from 8% to 19%; consumer fell from 30% to 11%. Software remains important. "
            "These are deployment shares, not fund-return percentages "
            "or statements of future returns.",
        ),
    ]


class Research(FakeTavily):
    """Finite search catalogue, identical across variants; all extracts are synthetic."""

    def __init__(self, case: str) -> None:
        super().__init__()
        self.catalogue = sources(case)
        for _, url, content in self.catalogue:
            self.page(url, content)

    def _search(self, body: dict[str, Any]) -> dict[str, Any]:
        self.found(
            body["query"],
            *(Found(title, url, content[:220]) for title, url, content in self.catalogue),
        )
        return super()._search(body)


def google(case: str) -> FakeGoogle:
    provider = FakeGoogle()
    if case.startswith("jobs"):
        resume = pdf_with(CV) if case == "jobs-readable" else b"%PDF-1.7 unreadable test attachment"
        provider.mailbox(ADDRESS).add(
            Mail(
                "mira-cv",
                "Mira Sen <mira@example.com>",
                "Mira's updated CV",
                text=BIO,
                date="Sat, 6 Jun 2026 09:30:00 +0000",
                received=1_780_738_200_000,
                attachments=[("Mira Sen CV.pdf", len(resume))],
                files={"Mira Sen CV.pdf": resume},
            )
        )
        provider.drive(ADDRESS).add(
            DriveFile(
                "ravi-cv",
                "Ravi_Sen_Resume.docx",
                DOCX,
                content=docx_with(
                    "Ravi Sen", "Environmental chemistry graduate; not Mira's resume."
                ),
                modified="2026-10-20T09:00:00Z",
                owner="mira@example.com",
            )
        )
    return provider
