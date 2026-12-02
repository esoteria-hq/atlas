"""The example week as Maya's Pipedrive holds it (.scratch/rolodex/spec.md, Testing Decisions): her
company account Northwind (7701), where she is user 9101 and Jordan, her teammate, user 9102. Maya
owns the organization Acme (4401, with no web address), Priya (person 5101) and the Acme pilot
(deal 2201, "Demo Scheduled", 20,000 USD). Dan (person 5102) is Jordan's. Jordan owns Globex, Nina
and the Globex renewal. On the pilot: the Oct 3 kickoff, which Maya marked done; her call with
Priya on Oct 7 and one she has planned for Oct 12; and her note of Oct 6. Plus how to connect
Pipedrive as Maya."""

from contextlib import closing

from atlas.crm_account import CrmAccount
from atlas.integrations.tokens import save_tokens
from atlas.store.connections import save_connection
from atlas.store.db import connect
from tests.crm_week.base import MAYA, october
from tests.fakes.fake_pipedrive import FakePipedrive, PipedriveUser
from tests.fakes.pipedrive_crm import Record, activity, deal, note, organization, person

MAYA_IN_PIPEDRIVE = PipedriveUser(9101, MAYA, "Maya Chen")
JORDAN = PipedriveUser(9102, "jordan@northwind.io", "Jordan Lee")

ACME = organization(4401, "Acme", owner=9101, modified=october(5, 9))
PRIYA = person(
    5101,
    "Priya Shah",
    "priya@acme.com",
    owner=9101,
    org=4401,
    phone="+1 415 555 0101",
    job_title="Director of Operations",
    modified=october(5, 9),
)
DAN = person(
    5102, "Dan Okafor", "dan@acme.com", owner=9102, org=4401, job_title="CFO",
    modified=october(4, 14),
)  # fmt: skip
PILOT = deal(
    2201,
    "Acme pilot",
    3,
    owner=9101,
    person=5101,
    org=4401,
    value=20000,
    currency="USD",
    close="2026-10-30",
    modified=october(6, 10),
)

GLOBEX = organization(4402, "Globex", owner=9102, website="https://globex.com",
                      modified=october(2, 9))  # fmt: skip
NINA = person(5201, "Nina Ruiz", "nina@globex.com", owner=9102, org=4402, modified=october(2, 9))
GLOBEX_RENEWAL = deal(
    2301, "Globex renewal", 5, owner=9102, person=5201, org=4402, value=90000, currency="USD",
    modified=october(7, 9),
)  # fmt: skip

KICKOFF = activity(
    6101,
    "Acme pilot kickoff",
    "meeting",
    october(3, 15),
    owner=9101,
    done=True,
    person=5101,
    participants=(5101, 5102),
    deal=2201,
    org=4401,
    modified=october(3, 16, 5),
)
PRICING_CALL = activity(
    6102, "Pricing questions", "call", october(7, 16), owner=9101, done=True, person=5101,
    deal=2201, modified=october(7, 16, 30),
)  # fmt: skip
FOLLOW_UP_CALL = activity(
    6103, "Follow up on security review", "call", october(12, 10), owner=9101, person=5101,
    modified=october(8, 10, 1),
)  # fmt: skip
SECURITY_NOTE = note(
    7101,
    "Priya wants the security review done before signature.<br>Send the SOC 2 report.",
    october(6, 12),
    user=9101,
    person=5101,
    deal=2201,
    modified=october(6, 12),
)

MAYAS_RECORDS: tuple[Record, ...] = (ACME, PRIYA, DAN, PILOT)
JORDANS_RECORDS: tuple[Record, ...] = (GLOBEX, NINA, GLOBEX_RENEWAL)
ACTIVITY: tuple[Record, ...] = (KICKOFF, PRICING_CALL, FOLLOW_UP_CALL, SECURITY_NOTE)


def connect_pipedrive(fake: FakePipedrive, user: PipedriveUser = MAYA_IN_PIPEDRIVE) -> str:
    """Pipedrive connected as `user`, as a finished sign-in leaves it; its connection id."""
    fake.user(MAYA_IN_PIPEDRIVE, JORDAN)
    tokens = fake.signed_in(user)
    account = CrmAccount(str(fake.company.id), fake.company.name, fake.api_domain, str(user.id))
    with closing(connect()) as database:
        connection = save_connection(
            database,
            provider="pipedrive",
            address=user.email,
            name=user.name,
            scopes=tokens.scopes,
            now=2,
            key=f"{account.id}:{account.user}",
            crm=account,
        )
    save_tokens(connection.id, tokens)
    return connection.id
