"""The CRM account a sign-in, and so the connection it makes, is in, with the user's own user there:
shared by integrations and the store, which the import rules keep apart. A QuickBooks company and a
Xero organisation are kept the same way."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CrmAccount:
    """One company's account in a CRM: its id (HubSpot's hub id, a Salesforce org's id,
    Pipedrive's company id), its name as the user knows it, where its API is reached when that
    differs by account (Salesforce's instance, Pipedrive's company address; empty for HubSpot), and
    the user's own user in it. A QuickBooks connection's is its company (the realm id), a Xero
    connection's its organisation (the tenant id every request names)."""

    id: str
    name: str
    address: str
    user: str
