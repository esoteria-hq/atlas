"""Writes users/noor-largebook.json: a made-up user whose Rolodex is far bigger than the index a
chat sees, with questions about people long out of touch. Run from the repo root:
`uv run python evals/rolodex-score/make_large_user.py`. The same file comes out every time."""

import json
import random
import re
import unicodedata
from pathlib import Path
from typing import NamedTuple

from large_user_deals import DEALS_AND_TOPICS
from large_user_mail import MEETINGS, NOISE, STORIES, Json, exchange

OUT = Path(__file__).parent / "users" / "noor-largebook.json"


class Company(NamedTuple):
    key: str
    name: str
    domain: str
    kind: str
    people_in_all: int


class Template(NamedTuple):
    subject: str
    theirs: str
    noors_reply: str


class Person(NamedTuple):
    name: str
    address: str
    company: str


COMPANIES = [
    Company("corvane", "Corvane", "corvane.com", "partner", 8),
    Company("halvard", "Halvard Bank", "halvardbank.com", "partner", 7),
    Company("orbitel", "Orbitel Payments", "orbitelpay.com", "partner", 5),
    Company("tessaro", "Tessaro", "tessaro.io", "partner", 5),
    Company("tidewater", "Tidewater Trust", "tidewatertrust.com", "partner", 6),
    Company("kitewire", "Kitewire", "kitewire.io", "partner", 5),
    Company("sablepoint", "Sablepoint", "sablepoint.io", "partner", 4),
    Company("meridel", "Meridel Software", "meridel.com", "partner", 6),
    Company("junco", "Junco Books", "junco.co", "partner", 5),
    Company("parallax", "Parallax Cloud", "parallaxcloud.io", "partner", 4),
    Company("pellucid", "Pellucid Commerce", "pellucid.com", "customer", 6),
    Company("fernhollow", "Fernhollow Clinics", "fernhollowclinics.com", "customer", 5),
    Company("moravia", "Moravia Travel", "moraviatravel.com", "customer", 5),
    Company("copperline", "Copperline Marketplace", "copperline.co", "customer", 6),
    Company("saltmarsh", "Saltmarsh Staffing", "saltmarsh.co", "customer", 5),
    Company("ashgrove", "Ashgrove Construction", "ashgrovebuild.com", "customer", 5),
    Company("lumenfield", "Lumenfield Energy", "lumenfield.com", "customer", 5),
    Company("quarrystone", "Quarrystone Foods", "quarrystone.com", "customer", 6),
    Company("pinecrest", "Pinecrest Logistics", "pinecrestlog.com", "customer", 5),
    Company("vireo", "Vireo Health", "vireohealth.co", "customer", 5),
    Company("kelso", "Kelso Marine", "kelsomarine.com", "customer", 4),
    Company("thistle", "Thistle & Rowe", "thistlerowe.com", "prospect", 5),
    Company("nimbra", "Nimbra Logistics", "nimbralogistics.com", "prospect", 4),
    Company("halcyon", "Halcyon Freight", "halcyonfreight.co", "prospect", 1),
    Company("aldergrove", "Aldergrove Insurance", "aldergrove.com", "prospect", 5),
    Company("granitepeak", "Granite Peak Hotels", "granitepeak.com", "prospect", 5),
    Company("sundial", "Sundial Media", "sundialmedia.co", "prospect", 5),
    Company("wrenfield", "Wrenfield University", "wrenfield.edu", "prospect", 4),
    Company("cobaltline", "Cobaltline Retail", "cobaltline.com", "prospect", 6),
    Company("marlowe", "Marlowe & Pike", "marlowepike.com", "prospect", 5),
    Company("oakhaven", "Oakhaven Property", "oakhaven.co", "prospect", 5),
    Company("tundra", "Tundra Outfitters", "tundraoutfitters.com", "prospect", 5),
    Company("solace", "Solace Biotech", "solacebio.com", "prospect", 4),
    Company("redfern", "Redfern Automotive", "redfernauto.com", "prospect", 5),
    Company("emberly", "Emberly Games", "emberly.io", "prospect", 4),
    Company("brackenridge", "Brackenridge Capital", "brackenridge.vc", "investor", 5),
    Company("larkspur", "Larkspur Ventures", "larkspur.vc", "investor", 4),
    Company("northgale", "Northgale Partners", "northgale.vc", "investor", 4),
    Company("cinderhill", "Cinder Hill Capital", "cinderhill.vc", "investor", 3),
    Company("driftwood", "Driftwood Labs", "driftwoodlabs.io", "vendor", 4),
    Company("stratum", "Stratum Legal", "stratumlegal.com", "vendor", 4),
    Company("ridgeway", "Ridgeway Events", "ridgewayevents.com", "vendor", 3),
    Company("inkwell", "Inkwell Studio", "inkwellstudio.co", "vendor", 3),
    Company("quorum", "Quorum Research", "quorumresearch.com", "vendor", 3),
    Company("bellhop", "Bellhop Travel Desk", "bellhoptravel.com", "vendor", 3),
]

ROLES = {
    "partner": [
        "partnerships manager",
        "head of alliances",
        "product manager",
        "solutions architect",
        "channel marketing lead",
        "account director",
        "integration engineer",
        "head of business development",
    ],
    "customer": [
        "accounts payable manager",
        "controller",
        "finance systems lead",
        "treasury analyst",
        "VP of finance",
        "payments operations lead",
        "assistant controller",
    ],
    "prospect": [
        "CFO",
        "controller",
        "head of finance",
        "AP lead",
        "director of finance",
        "finance manager",
        "VP of operations",
    ],
    "investor": ["partner", "principal", "associate", "platform lead", "venture partner"],
    "vendor": [
        "account manager",
        "customer success manager",
        "project lead",
        "sales director",
        "engagement partner",
    ],
}

TEMPLATES = {
    "partner": [
        Template(
            "Hello from {company}",
            "Hi Noor, I'm {first}, {role} at {company}. I've just taken over our side of the "
            "Ledgerline relationship and wanted to say hello. Happy to set up a call whenever "
            "suits.\n\n{first}",
            "Hi {first}, welcome, and thanks for reaching out. Let's find time next week.\n\nNoor",
        ),
        Template(
            "{company} x Ledgerline webinar",
            "Hi Noor, {first} here ({role}, {company}). Would Ledgerline co-host a webinar for our "
            "customers on paying suppliers faster?\n\n{first}",
            "Hi {first}, we'd love to. I'll send a few dates and a draft outline.\n\nNoor",
        ),
        Template(
            "Referral agreement edits",
            "Noor, {first} from {company} ({role}). Our legal team returned the referral "
            "agreement with two small edits.\n\n{first}",
            "Thanks {first}, I'll get them to our counsel and come back to you.\n\nNoor",
        ),
        Template(
            "Partner directory listing",
            "Hi Noor, it's {first}, {role} at {company}. Can you send a logo and a short "
            "description for our partner directory?\n\n{first}",
            "Hi {first}, sending both today. Thanks for listing us.\n\nNoor",
        ),
        Template(
            "Roadmap sync",
            "Hi Noor, {first} ({role} at {company}) here. Our team is planning next half's "
            "roadmap; anything from Ledgerline's side we should hear about?\n\n{first}",
            "Thanks {first}. Two asks from us; I'll write them up and send them over.\n\nNoor",
        ),
        Template(
            "Good to meet you",
            "Noor, {first} from {company}. Good to meet you at the payments summit. I'm the "
            "{role} there; let's stay in touch.\n\n{first}",
            "Great meeting you too, {first}. Let's catch up next quarter.\n\nNoor",
        ),
    ],
    "customer": [
        Template(
            "Second approver on invoices",
            "Hi Noor, {first} here, {role} at {company}. Our account manager is out; who can help "
            "us set up a second approver on large invoices?\n\n{first}",
            "Hi {first}, Mateo on our team will reach out today to set it up.\n\nNoor",
        ),
        Template(
            "Thank you from {company}",
            "Noor, {first} from {company} ({role}). A quick note: month-end close took two days "
            "less this time thanks to the payouts export.\n\n{first}",
            "That's great to hear, {first}. Thanks for telling me.\n\nNoor",
        ),
        Template(
            "Case study",
            "Hi Noor, it's {first}, {role} at {company}. Our marketing team said you asked about "
            "a case study. We're open to it after our audit.\n\n{first}",
            "Thanks {first}, I'll check back after your audit.\n\nNoor",
        ),
        Template(
            "Onboarding new suppliers",
            "Hi Noor, {first} ({role}, {company}). We're adding a batch of new suppliers next "
            "month; anything we should do to make onboarding smoother?\n\n{first}",
            "Hi {first}, send them the onboarding link in bulk; I'll share a short guide.\n\nNoor",
        ),
        Template(
            "Renewal form",
            "Noor, {first} from {company}. I'm the {role}; our renewal form is with our "
            "signatory, expect it back soon.\n\n{first}",
            "Thanks {first}, appreciated.\n\nNoor",
        ),
        Template(
            "Paying suppliers in Canadian dollars",
            "Hi Noor, {first}, {role} at {company}. Could Ledgerline pay suppliers in Canadian "
            "dollars? It would help our team a lot.\n\n{first}",
            "Thanks {first}, I've passed it to our product team and will let you know.\n\nNoor",
        ),
    ],
    "prospect": [
        Template(
            "Ledgerline for {company}",
            "Hi Noor, I'm {first}, {role} at {company}. We're looking at ways to stop paying "
            "suppliers by check. Could you share how Ledgerline works?\n\n{first}",
            "Hi {first}, thanks for reaching out. I'll send an overview and a few times to "
            "talk.\n\nNoor",
        ),
        Template(
            "After the demo",
            "Noor, {first} here ({role}, {company}). Thanks for the demo. We're not ready to move "
            "this quarter, but keep us in mind.\n\n{first}",
            "Understood, {first}. I'll check in later in the year.\n\nNoor",
        ),
        Template(
            "How you charge",
            "Hi Noor, {first} from {company}. I'm the {role}; do you charge per payment or per "
            "seat?\n\n{first}",
            "Hi {first}, per payment, with no seat fees. I'll send our pricing sheet.\n\nNoor",
        ),
        Template(
            "Security questionnaire",
            "Hi Noor, {first}, {role} at {company}. Our IT team needs your security "
            "questionnaire answered before a trial.\n\n{first}",
            "Thanks {first}, I'll have it back to you within a week.\n\nNoor",
        ),
        Template(
            "Your talk at the finance meetup",
            "Hi Noor, {first} ({role} at {company}). Enjoyed your talk on supplier payments at "
            "the meetup.\n\n{first}",
            "Thanks {first}! Happy to chat any time.\n\nNoor",
        ),
        Template(
            "Trial account",
            "Noor, {first} from {company} ({role}). Can we get a trial account for our AP "
            "team?\n\n{first}",
            "Hi {first}, done. You'll get the invite today.\n\nNoor",
        ),
    ],
    "investor": [
        Template(
            "Portfolio companies",
            "Hi Noor, {first}, {role} at {company}. We back a few fintechs that may want to "
            "partner with Ledgerline. Open to a short call?\n\n{first}",
            "Hi {first}, gladly. Send a few times.\n\nNoor",
        ),
        Template(
            "Your quarterly update",
            "Noor, thanks for the partnerships section of the quarterly update. It was the "
            "clearest part.\n\n{first} ({role}, {company})",
            "Thanks {first}, glad it was useful.\n\nNoor",
        ),
        Template(
            "Coffee?",
            "Hi Noor, {first} here, {role} at {company}. I'm in town next week; coffee?\n\n{first}",
            "Would love to, {first}. Tuesday morning?\n\nNoor",
        ),
        Template(
            "Market map",
            "Hi Noor, {first} ({role} at {company}). We're drawing a B2B payments market map; can "
            "we include Ledgerline?\n\n{first}",
            "Of course, {first}. I'll send our one-liner.\n\nNoor",
        ),
    ],
    "vendor": [
        Template(
            "Contract renewal",
            "Hi Noor, {first}, {role} at {company}. Your contract with us renews next month; any "
            "changes you'd like?\n\n{first}",
            "Thanks {first}, no changes on our side.\n\nNoor",
        ),
        Template(
            "Last month's invoice",
            "Noor, {first} from {company} ({role}). Our invoice for last month is attached.\n\n"
            "{first}",
            "Thanks {first}, I've sent it to our finance team.\n\nNoor",
        ),
        Template(
            "Kickoff",
            "Hi Noor, {first} here, {role} at {company}. Looking forward to working together; "
            "I'll be your main contact.\n\n{first}",
            "Great, {first}. Talk soon.\n\nNoor",
        ),
        Template(
            "Checking in",
            "Hi Noor, {first} ({role}, {company}). How is everything going on your side?\n\n"
            "{first}",
            "All good, {first}, thanks for checking.\n\nNoor",
        ),
    ],
}

FIRST = """
Adaeze Aditya Ahmed Aiko Alejandro Alina Anaïs Andrei Anjali Ayumi Bao Bilal Bruno Camila Carmen
Chenxi Chidi Chloé Clara Dalia Darius Diego Divya Dong-hyun Efua Emeka Esra Ewa Farah Felipe
Fatima Freya Gustavo Hamid Haruto Hye-jin Inés Ivan Jae-won Jamal Javier Jin Joana Jonas Kai
Kamala Karim Keanu Kofi Lars Layla Lena Linh Lorenzo Luis Magnus Malik Mariam Marta Matías
Mehmet Mira Nasser Nikhil Nilufar Oksana Olumide Omar Paulo Pedro Qian Rania Rashid Renata
Ricardo Rin Sakura Salma Samir Sana Santiago Selin Shreya Siddharth Simone Soo-ah Tariq Thandiwe
Tiago Uchenna Valentina Vikram Wanjiru Wei Xavier Yaw Yerlan Yuki Zainab Zeynep Ziad""".split()  # noqa: SIM905 - a block of names reads easier than a list

LAST = """
Abara Abebe Adeyemi Agarwal Aguilar Akhtar Albrecht Alvarado Amini Andersen Aoki Arslan Avila
Azizi Bakshi Balogun Banerjee Barros Bauer Bergström Bianchi Bose Brennan Cabrera Calloway
Carvalho Castro Černý Chandra Chaudhry Cho Choi Costa Cruz Dang Dasgupta Delacroix Dimitrov
Dlamini Duong Eklund Esposito Farouk Fischer Fonseca Fujita Gallo Garza Ghosh Goldberg Gonzaga
Grant Guerrero Gupta Hakimi Hansen Haque Hartmann Hoang Horváth Hossain Huang Ibrahim Ikeda
Iqbal Ivanova Jaber Jankowski Jensen Joshi Kamau Kang Karimi Kaur Kowalczyk Kozak Kraus Kumar
Lam Larsen Lindqvist Lopes Lungu Machado Mahlangu Mansour Martins Matsumoto Medina Mendes
Moreira Murphy Nair Nakamura Navarro Ndlovu Nguyen Novak Núñez Obi Oduya Ogunleye Okeke Olsen
Ortiz Osei Öztürk Park Patel Pereira Petrov Pham Quispe Rahman Ramos Rasmussen Reyes Ríos Rossi
Saito Salazar Santos Sato Schmidt Sen Serrano Shah Silva Sokolova Suzuki Takahashi Tan Teo
Torres Tran Ueda Usman Varga Vásquez Vega Wagner Walsh Wang Weiss Wu Yadav Yamamoto Yilmaz Yoon
Zamora Zhang Zieliński Achebe Haugland Castellanos Deshmukh Echeverría Feldman Gallagher Hidalgo
Ishikawa Jovanović Kiplagat Lacroix Mwangi Nakashima Oyelaran Przybylski Rautio Sandoval Thorsen
Uzoma Valdivia Whitaker Xiong Yeboah Zubiri""".split()  # noqa: SIM905 - a block of names reads easier than a list

HAND = {
    "zara": Person("Zara Whitfield", "zara@ledgerline.io", "ledgerline"),
    "mateo": Person("Mateo Alvarez", "mateo@ledgerline.io", "ledgerline"),
    "rosalind": Person("Rosalind Achterberg", "rosalind@ledgerline.io", "ledgerline"),
    "kenji": Person("Kenji Morimoto", "kenji@ledgerline.io", "ledgerline"),
    "leila": Person("Leila Farahani", "leila@ledgerline.io", "ledgerline"),
    "tomasz": Person("Tomasz Wierzbicki", "tomasz.wierzbicki@corvane.com", "corvane"),
    "sofia": Person("Sofia Marchetti", "sofia.marchetti@corvane.com", "corvane"),
    "kwame": Person("Kwame Asante", "kwame.asante@halvardbank.com", "halvard"),
    "beatriz": Person("Beatriz Lemos", "beatriz.lemos@halvardbank.com", "halvard"),
    "daniel": Person("Daniel Okoye", "daniel.okoye@halvardbank.com", "halvard"),
    "lucas": Person("Lucas Ferreira", "lucas@orbitelpay.com", "orbitel"),
    "ifeoma": Person("Ifeoma Chukwu", "ifeoma@tessaro.io", "tessaro"),
    "grace": Person("Grace Liang", "grace.liang@tidewatertrust.com", "tidewater"),
    "yusuf": Person("Yusuf Erdem", "yusuf@kitewire.io", "kitewire"),
    "dmitri": Person("Dmitri Volkov", "dmitri@sablepoint.io", "sablepoint"),
    "marisol": Person("Marisol Fuentes", "marisol.fuentes@pellucid.com", "pellucid"),
    "gabriel": Person("Gabriel Moreau", "gabriel.moreau@pellucid.com", "pellucid"),
    "hana": Person("Hana Kobayashi", "hana@fernhollowclinics.com", "fernhollow"),
    "chiara": Person("Chiara Bellini", "chiara.bellini@moraviatravel.com", "moravia"),
    "sebastian": Person("Sebastián Ortega", "sebastian@copperline.co", "copperline"),
    "owen": Person("Owen Mbeki", "owen.mbeki@thistlerowe.com", "thistle"),
    "elif-old": Person("Elif Demir", "elif.demir@nimbralogistics.com", "nimbra"),
    "elif": Person("Elif Demir", "elif@halcyonfreight.co", "halcyon"),
    "nadia": Person("Nadia Rahimi", "nadia.rahimi@aldergrove.com", "aldergrove"),
    "amara": Person("Amara Nwosu", "amara@brackenridge.vc", "brackenridge"),
    "henry": Person("Henry Castellano", "henry@brackenridge.vc", "brackenridge"),
    "priyanka": Person("Priyanka Venkataraman", "priyanka@larkspur.vc", "larkspur"),
    "rohan": Person("Rohan Kapoor", "rohan@driftwoodlabs.io", "driftwood"),
}

NOISE_SENDERS = {
    "clearing": "Clearing House Notes <news@clearinghousenotes.com>",
    "summit": "Partner Payments Summit <events@partnerpaymentssummit.io>",
    "tallyroll": "Tallyroll <receipts@tallyroll.com>",
    "skyway": "Skyway Air <noreply@skywayair.com>",
    "leadforge": "Brandon Kessler <brandon@leadforge.io>",
    "growthpilot": "Olivia Strand <olivia@growthpilot.co>",
}


QUESTIONS = [
    {
        "id": "corvane-certification",
        "kind": "who",
        "ask": "Who at Corvane handles our API certification?",
        "must": [["wierzbicki", "tomasz"]],
        "evidence": ["corvane-cert"],
        "about": ["tomasz.wierzbicki@corvane.com"],
    },
    {
        "id": "quillfield-route",
        "kind": "introduction",
        "ask": "Who offered to introduce me to someone at Quillfield?",
        "must": [["nwosu", "amara"]],
        "evidence": ["brackenridge-quillfield"],
        "about": ["amara@brackenridge.vc"],
    },
    {
        "id": "tessaro-promise",
        "kind": "owed",
        "ask": "What did I promise Ifeoma at Tessaro?",
        "must": [["revenue share", "rev share", "revenue-share", "revenue split"], ["reference"]],
        "evidence": ["tessaro-terms"],
        "about": ["ifeoma@tessaro.io"],
    },
    {
        "id": "halvard-cutoff",
        "kind": "changed",
        "ask": "What's Halvard Bank's same-day cutoff for our payouts now?",
        "must": [["2:30", "2.30", "14:30", "half past two"]],
        "evidence": ["halvard-cutoff-change"],
        "about": ["kwame.asante@halvardbank.com"],
    },
    {
        "id": "halvard-kyb",
        "kind": "who",
        "ask": "Who at Halvard Bank is reviewing our KYB program?",
        "must": [["lemos", "beatriz"]],
        "evidence": ["halvard-kyb"],
        "about": ["beatriz.lemos@halvardbank.com"],
    },
    {
        "id": "sablepoint-owed",
        "kind": "owed",
        "ask": "What is Dmitri at Sablepoint supposed to send me?",
        "must": [["pci", "attestation"], ["forecast"]],
        "evidence": ["sablepoint-next"],
        "about": ["dmitri@sablepoint.io"],
    },
    {
        "id": "pellucid-sellers",
        "kind": "old detail",
        "ask": "Roughly how many sellers does Pellucid Commerce pay out to each month, and which "
        "ERP are they on?",
        "must": [["3400", "3.4k", "3.4 thousand", "thirty-four hundred", "3 400"], ["netsuite"]],
        "evidence": ["pellucid-kickoff"],
        "about": ["marisol.fuentes@pellucid.com"],
    },
    {
        "id": "vantorra-route",
        "kind": "introduction",
        "ask": "Who did Lucas Ferreira say I should talk to at Vantorra?",
        "must": [["tanaka"]],
        "evidence": ["orbitel-vantorra"],
        "about": ["lucas@orbitelpay.com"],
    },
    {
        "id": "elif-now",
        "kind": "changed",
        "ask": "Where does Elif Demir work now, and in what role?",
        "must": [["halcyon"], ["procurement"]],
        "evidence": ["elif-moved"],
        "about": ["elif@halcyonfreight.co", "elif.demir@nimbralogistics.com"],
    },
    {
        "id": "thistle-quote",
        "kind": "old detail",
        "ask": "What rate did I quote Thistle & Rowe for virtual cards, and was there a minimum?",
        "must": [["0.9", "90 basis points", "90 bps", "90bps"], ["250"]],
        "evidence": ["thistle-quote"],
        "about": ["owen.mbeki@thistlerowe.com"],
    },
    {
        "id": "larkspur-churn",
        "kind": "who",
        "ask": "Who at Larkspur Ventures asked me about partner churn during their diligence?",
        "must": [["venkataraman", "priyanka"]],
        "evidence": ["larkspur-churn"],
        "about": ["priyanka@larkspur.vc"],
    },
    {
        "id": "fernhollow-clinics",
        "kind": "changed",
        "ask": "How many clinics is Fernhollow rolling Ledgerline out to now?",
        "must": [["31", "thirty-one", "thirty one"]],
        "evidence": ["fernhollow-expand"],
        "about": ["hana@fernhollowclinics.com"],
    },
    {
        "id": "fraud-scoring-partner",
        "kind": "described",
        "ask": "Someone whose company rates how risky B2B payments are pitched us a partnership."
        " Who was it, and at which company?",
        "must": [["dmitri", "volkov"], ["sablepoint"]],
        "evidence": ["sablepoint-intro"],
        "about": ["dmitri@sablepoint.io"],
    },
    {
        "id": "wholesaler-on-checks",
        "kind": "described",
        "ask": "Which home goods wholesaler talked to me about getting off paper checks, and who"
        " was my contact there?",
        "must": [["thistle"], ["owen", "mbeki"]],
        "evidence": ["thistle-first"],
        "about": ["owen.mbeki@thistlerowe.com"],
    },
    {
        "id": "dinner-invite",
        "kind": "described",
        "ask": "Who invited me to a dinner with their portfolio's founders?",
        "must": [["amara", "nwosu"]],
        "evidence": ["brackenridge-dinner"],
        "about": ["amara@brackenridge.vc"],
    },
    {
        "id": "same-customers",
        "kind": "described",
        "ask": "Which partnerships VP said we keep bumping into each other at the same customers?",
        "must": [["lucas", "ferreira"], ["orbitel"]],
        "evidence": ["orbitel-hello"],
        "about": ["lucas@orbitelpay.com"],
    },
    {
        "id": "tessaro-deal",
        "kind": "deal",
        "ask": "What did I end up offering Tessaro, and why hasn't their partner committee "
        "approved it yet?",
        "must": [
            ["25%", "25 percent", "twenty-five percent", "25 per cent"],
            ["exclusivity", "exclusive"],
            ["90-day", "90 day", "ninety-day", "ninety day"],
            ["quarterly"],
        ],
        "evidence": ["tessaro-terms", "tessaro-committee"],
        "about": ["ifeoma@tessaro.io"],
    },
    {
        "id": "fernhollow-terms",
        "kind": "deal",
        "ask": "How did Fernhollow's pricing change when they went to all their clinics, and who "
        "still has to sign off?",
        "must": [
            ["40 cents", "$0.40", "40c", "40¢"],
            ["30 cents", "$0.30", "30c", "30¢"],
            ["finance committee"],
            ["funding account"],
        ],
        "evidence": ["fernhollow-expand", "fernhollow-pricing"],
        "about": ["hana@fernhollowclinics.com"],
    },
    {
        "id": "larkspur-references",
        "kind": "topic",
        "ask": "Which partners did I ask to speak with Larkspur for their diligence, and what did "
        "each of them say?",
        "must": [
            ["lucas", "ferreira", "orbitel"],
            ["kwame", "asante", "halvard"],
            ["policy"],
            ["letter"],
        ],
        "evidence": ["larkspur-references", "orbitel-reference", "halvard-reference"],
        "about": ["priyanka@larkspur.vc", "lucas@orbitelpay.com", "kwame.asante@halvardbank.com"],
    },
    {
        "id": "kyb-review",
        "kind": "topic",
        "ask": "What did Halvard's review of our KYB program find, and what has been done about it "
        "since?",
        "must": [
            ["beneficial owner", "ubo"],
            ["60 days", "sixty days", "60-day", "sixty-day"],
            ["driftwood", "rohan"],
            ["dissolved", "offboard", "off-board"],
        ],
        "evidence": ["halvard-kyb-findings", "driftwood-rerun"],
        "about": ["beatriz.lemos@halvardbank.com", "rohan@driftwoodlabs.io"],
    },
]


def ascii_word(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", plain.lower())


def generated(rng: random.Random) -> tuple[dict[str, str], list[Json]]:
    taken = {person.name for person in HAND.values()}
    hand_at = [person.company for person in HAND.values()]
    surnames = rng.sample(LAST, len(LAST))
    people: dict[str, str] = {}
    threads: list[Json] = []
    for company in COMPANIES:
        for _ in range(company.people_in_all - hand_at.count(company.key)):
            first, last = rng.choice(FIRST), surnames[len(people) % len(surnames)]
            while f"{first} {last}" in taken:
                first = rng.choice(FIRST)
            taken.add(f"{first} {last}")
            address = f"{ascii_word(first)}.{ascii_word(last)}@{company.domain}"
            person = f"{ascii_word(first)}-{ascii_word(last)}-{company.key}"
            people[person] = f"{first} {last} <{address}>"
            template = rng.choice(TEMPLATES[company.kind])
            words = {
                "first": first,
                "company": company.name,
                "role": rng.choice(ROLES[company.kind]),
            }
            threads.append(
                exchange(
                    f"{company.key}-{ascii_word(first)}-{ascii_word(last)}",
                    template.subject.format(**words),
                    person,
                    rng.randint(5, 330),
                    template.theirs.format(**words),
                    template.noors_reply.format(**words),
                )
            )
    return people, threads


def user() -> Json:
    people, threads = generated(random.Random(521))
    return {
        "id": "noor-largebook",
        "about": "Head of Partnerships at a B2B payments company, with a Rolodex far bigger than "
        "the index a chat sees: partners, customers, prospects, investors and vendors across "
        "dozens of companies, most of them out of touch for months, and questions about people "
        "far down the index.",
        "user": {"name": "Noor Haddad", "address": "noor@ledgerline.io"},
        "people": {
            "me": "Noor Haddad <noor@ledgerline.io>",
            **{key: f"{person.name} <{person.address}>" for key, person in HAND.items()},
            **NOISE_SENDERS,
            **people,
        },
        "threads": [*STORIES, *DEALS_AND_TOPICS, *threads, *NOISE],
        "meetings": MEETINGS,
        "questions": QUESTIONS,
    }


if __name__ == "__main__":
    OUT.write_text(json.dumps(user(), indent=2, ensure_ascii=False) + "\n")
