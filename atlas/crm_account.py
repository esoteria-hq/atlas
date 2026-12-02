"""The CRM account a sign-in, and so the connection it makes, is in, with the rep's own user there:
shared by integrations (who signed in, and where) and the store (each connection), which the
import rules keep apart. A QuickBooks company is kept the same way: its realm id, its name, its
API address and who signed in; so is a Xero organisation: its tenant id, its name and who signed
in."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CrmAccount:
    """One company's account in a CRM: its id (HubSpot's hub id, a Salesforce org's id,
    Pipedrive's company id), its name as the rep knows it (HubSpot: the account's domain;
    Salesforce: the org's name; Pipedrive: the company's name), where its API is reached when that
    differs by account (Salesforce's instance, such as https://northwind.my.salesforce.com;
    Pipedrive's company address, such as https://northwind.pipedrive.com; empty for HubSpot, whose
    API has one address), and the rep's own user in it (HubSpot: their owner id; Salesforce and
    Pipedrive: their user id), whose records are the rep's. A QuickBooks connection's is its
    company: the realm id, the company's name, its API address
    (https://quickbooks.api.intuit.com/v3/company/<realm id>, or the sandbox's) and who signed in
    (their Intuit `sub`). A Xero connection's is its organisation: the tenant id every request
    names, the organisation's name, no address (Xero's API has one) and who signed in (their Xero
    `sub`)."""

    id: str
    name: str
    address: str
    user: str
