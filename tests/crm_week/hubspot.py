"""The example week as Maya's HubSpot holds it (.scratch/rolodex/spec.md, Testing Decisions): her
account northwind.io, where she is owner 301 and Jordan, her teammate, owner 302. Maya owns Acme
(company 88120), Priya (contact 5512) and the Acme pilot (deal 18273645, "Presentation scheduled",
20,000 USD), which Dan (contact 5513, Jordan's) is on too. Jordan owns Globex, Nina and the Globex
renewal. On the pilot: the Oct 3 kickoff, which HubSpot marks completed; Maya's call with Priya on
Oct 7 and one Priya didn't answer on Oct 8; Maya's note of Oct 6; and her Oct 1 proposal, logged
from Gmail. Plus how to connect HubSpot as Maya."""

from contextlib import closing

from atlas.crm_account import CrmAccount
from atlas.integrations.tokens import save_tokens
from atlas.store.connections import save_connection
from atlas.store.db import connect
from tests.crm_week.base import MAYA, october
from tests.fakes.fake_hubspot import FakeHubSpot, HubSpotUser
from tests.fakes.hubspot_crm import Record, call, company, contact, deal, email, meeting, note

MAYA_IN_HUBSPOT = HubSpotUser("301", 9001, MAYA, "Maya", "Chen")
JORDAN = HubSpotUser("302", 9002, "jordan@northwind.io", "Jordan", "Lee")

ACME = company(
    "88120",
    "Acme",
    "acme.com",
    website="https://www.acme.com",
    industry="COMPUTER_SOFTWARE",
    employees="250",
    owner="301",
    modified=october(5, 9),
)
PRIYA = contact(
    "5512",
    "priya@acme.com",
    first="Priya",
    last="Shah",
    title="Director of Operations",
    phone="+1 415 555 0101",
    company="Acme Inc",
    lifecycle="opportunity",
    owner="301",
    companies=("88120",),
    modified=october(5, 9),
)
DAN = contact(
    "5513",
    "dan@acme.com",
    first="Dan",
    last="Okafor",
    title="CFO",
    owner="302",
    companies=("88120",),
    modified=october(4, 14),
)
PILOT = deal(
    "18273645",
    "Acme pilot",
    "presentationscheduled",
    amount="20000",
    currency="USD",
    close=october(30, 0),
    owner="301",
    contacts=("5512", "5513"),
    companies=("88120",),
    modified=october(6, 10),
)

GLOBEX = company("99001", "Globex", "globex.com", owner="302", modified=october(2, 9))
NINA = contact(
    "7001",
    "nina@globex.com",
    first="Nina",
    last="Ruiz",
    owner="302",
    companies=("99001",),
    modified=october(2, 9),
)
GLOBEX_RENEWAL = deal(
    "18270001",
    "Globex renewal",
    "contractsent",
    amount="90000",
    currency="USD",
    owner="302",
    contacts=("7001",),
    companies=("99001",),
    modified=october(7, 9),
)

KICKOFF = meeting(
    "61001",
    "Acme pilot kickoff",
    october(3, 15),
    outcome="COMPLETED",
    owner="301",
    contacts=("5512", "5513"),
    deals=("18273645",),
    modified=october(3, 16, 5),
)
PRICING_CALL = call(
    "71001",
    "Pricing questions",
    october(7, 16),
    direction="OUTBOUND",
    owner="301",
    contacts=("5512",),
    modified=october(7, 16, 30),
)
MISSED_CALL = call(
    "71002",
    "Follow up on security review",
    october(8, 10),
    status="NO_ANSWER",
    owner="301",
    contacts=("5512",),
    modified=october(8, 10, 1),
)
SECURITY_NOTE = note(
    "81001",
    "Priya wants the security review done before signature.<br>Send the SOC 2 report.",
    october(6, 12),
    owner="301",
    contacts=("5512",),
    deals=("18273645",),
    modified=october(6, 12),
)
PROPOSAL_LOGGED = email(
    "91001",
    "Pilot proposal",
    october(1, 9, 14),
    sender=MAYA,
    to=("priya@acme.com",),
    owner="301",
    contacts=("5512",),
    modified=october(1, 9, 13),
)

MAYAS_RECORDS: tuple[Record, ...] = (ACME, PRIYA, DAN, PILOT)
JORDANS_RECORDS: tuple[Record, ...] = (GLOBEX, NINA, GLOBEX_RENEWAL)
ACTIVITY: tuple[Record, ...] = (KICKOFF, PRICING_CALL, MISSED_CALL, SECURITY_NOTE, PROPOSAL_LOGGED)


def connect_hubspot(fake: FakeHubSpot, user: HubSpotUser = MAYA_IN_HUBSPOT) -> str:
    """HubSpot connected as `user`, as a finished sign-in leaves it; its connection id."""
    fake.user(MAYA_IN_HUBSPOT, JORDAN)
    tokens = fake.signed_in(user)
    account = CrmAccount(str(fake.account.hub_id), fake.account.domain, "", user.owner_id)
    with closing(connect()) as database:
        connection = save_connection(
            database,
            provider="hubspot",
            address=user.email,
            name=f"{user.first_name} {user.last_name}",
            scopes=tokens.scopes,
            now=2,
            key=f"{account.id}:{account.user}",
            crm=account,
        )
    save_tokens(connection.id, tokens)
    return connection.id
