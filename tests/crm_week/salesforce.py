"""The example week as Maya's Salesforce holds it (.scratch/rolodex/spec.md, Testing Decisions): her
org Northwind, where Jordan is her teammate. Maya owns Acme (an account typed Prospect), Priya and
the Acme pilot (an opportunity at Qualification, 20,000), whose contact roles name Priya (primary)
and Dan, who is Jordan's contact. Jordan owns Globex, Nina and the Globex renewal. On the pilot: the
Oct 3 kickoff (an Event, long over); Maya's call with Priya on Oct 7 (a completed Task); her
Lightning note of Oct 6; and her Oct 1 proposal, logged from Gmail (an EmailMessage). Ken is a
lead of Maya's. Plus how to connect Salesforce as Maya."""

from contextlib import closing
from datetime import date

from atlas.crm_account import CrmAccount
from atlas.integrations.tokens import save_tokens
from atlas.store.connections import save_connection
from atlas.store.db import connect
from tests.crm_week.base import MAYA, october
from tests.fakes.fake_salesforce import FakeSalesforce, SalesforceUser
from tests.fakes.salesforce_org import (
    Made,
    account,
    contact,
    content_note,
    email_message,
    event,
    lead,
    opportunity,
    task,
)

MAYA_IN_SALESFORCE = SalesforceUser("005NW00000MAYA0AAA", MAYA, "Maya", "Chen")
JORDAN = SalesforceUser("005NW00000JORD0AAA", "jordan@northwind.io", "Jordan", "Lee")
INSTANCE = "https://northwind.my.salesforce.com"

ACME_ID, PRIYA_ID, DAN_ID = "001NW00000ACME0AAA", "003NW00000PRIY0AAA", "003NW00000DANO0AAA"
PILOT_ID = "006NW00000PILO0AAA"

ACME = account(
    ACME_ID,
    "Acme",
    website="https://www.acme.com",
    industry="Technology",
    employees=250,
    type="Prospect",
    owner=MAYA_IN_SALESFORCE.id,
    modified=october(5, 9),
)
PRIYA = contact(
    PRIYA_ID,
    "priya@acme.com",
    first="Priya",
    last="Shah",
    title="Director of Operations",
    phone="+1 415 555 0101",
    account=ACME_ID,
    owner=MAYA_IN_SALESFORCE.id,
    modified=october(5, 9),
)
DAN = contact(
    DAN_ID,
    "dan@acme.com",
    first="Dan",
    last="Okafor",
    title="CFO",
    account=ACME_ID,
    owner=JORDAN.id,
    modified=october(4, 14),
)
PILOT = opportunity(
    PILOT_ID,
    "Acme pilot",
    "Qualification",
    amount=20000.0,
    close=date(2026, 10, 30),
    account=ACME_ID,
    owner=MAYA_IN_SALESFORCE.id,
    roles=((PRIYA_ID, "Decision Maker"), (DAN_ID, "Economic Buyer")),
    modified=october(6, 10),
)
KEN = lead(
    "00QNW00000KENI0AAA",
    "ken@initech.com",
    first="Ken",
    last="Ito",
    title="Head of IT",
    company="Initech",
    owner=MAYA_IN_SALESFORCE.id,
    modified=october(5, 11),
)

GLOBEX = account("001NW00000GLBX0AAA", "Globex", website="globex.com", owner=JORDAN.id,
                 modified=october(2, 9))  # fmt: skip
NINA = contact("003NW00000NINA0AAA", "nina@globex.com", first="Nina", last="Ruiz",
               account="001NW00000GLBX0AAA", owner=JORDAN.id, modified=october(2, 9))  # fmt: skip
GLOBEX_RENEWAL = opportunity(
    "006NW00000RENW0AAA",
    "Globex renewal",
    "Negotiation/Review",
    amount=90000.0,
    account="001NW00000GLBX0AAA",
    owner=JORDAN.id,
    roles=(("003NW00000NINA0AAA", "Decision Maker"),),
    modified=october(7, 9),
)

KICKOFF = event(
    "00UNW00000KICK0AAA",
    "Acme pilot kickoff",
    october(3, 15),
    october(3, 16),
    who=PRIYA_ID,
    what=PILOT_ID,
    owner=MAYA_IN_SALESFORCE.id,
    modified=october(3, 16, 5),
)
PRICING_CALL = task(
    "00TNW00000CALL0AAA",
    "Pricing questions",
    subtype="Call",
    call_type="Outbound",
    completed=october(7, 16),
    who=PRIYA_ID,
    owner=MAYA_IN_SALESFORCE.id,
    modified=october(7, 16, 30),
)
SECURITY_NOTE = content_note(
    "069NW00000NOTE0AAA",
    "Security review",
    "Priya wants the security review done before signature. Send the SOC 2 report.",
    owner=MAYA_IN_SALESFORCE.id,
    linked=(PRIYA_ID, PILOT_ID),
    modified=october(6, 12),
)
PROPOSAL_LOGGED = email_message(
    "02sNW00000PROP0AAA",
    "Pilot proposal",
    october(1, 9, 13),
    sender=MAYA,
    sender_name="Maya Chen",
    to=("priya@acme.com",),
    created_by=MAYA_IN_SALESFORCE.id,
    relations=(PRIYA_ID,),
    modified=october(1, 9, 13),
)

MAYAS_RECORDS: tuple[Made, ...] = (ACME, PRIYA, DAN, PILOT)
JORDANS_RECORDS: tuple[Made, ...] = (GLOBEX, NINA, GLOBEX_RENEWAL)
ACTIVITY: tuple[Made, ...] = (KICKOFF, PRICING_CALL, SECURITY_NOTE, PROPOSAL_LOGGED)


def connect_salesforce(fake: FakeSalesforce, user: SalesforceUser = MAYA_IN_SALESFORCE) -> str:
    """Salesforce connected as `user`, as a finished sign-in leaves it; its connection id."""
    fake.user(MAYA_IN_SALESFORCE, JORDAN)
    tokens = fake.signed_in(user)
    org = fake.org_info
    crm = CrmAccount(org.id, org.name, f"https://{org.instance}", user.id)
    with closing(connect()) as database:
        connection = save_connection(
            database,
            provider="salesforce",
            address=user.email,
            name=f"{user.first_name} {user.last_name}",
            scopes=tokens.scopes,
            now=2,
            key=f"{crm.id}:{crm.user}",
            crm=crm,
        )
    save_tokens(connection.id, tokens)
    return connection.id
