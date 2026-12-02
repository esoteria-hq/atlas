# Campaign activity keeps the selected CRM current

The rep asked for campaigns to keep the CRM and their client database current as sends and
replies happen, including adding missing people. Requested campaign record-keeping uses current
runtime scope; a saved plan never authorizes a write by itself.

Atlas selects the sole admitted native CRM for send plans, asks for a choice when multiple are
available, and honors crm_sync=false. A sender configured for external CRM recording suppresses
a second automatic recorder unless the rep explicitly selects a CRM. Native lifecycle adapters
cover HubSpot, Salesforce and Pipedrive; other CRMs retain discovered-operation workflows.

Actual observed sends/replies drive contact lookup and activity notes. Exact email lookup precedes
creation; current Rolodex facts supply known identity fields. A delegated sender is a separate
person from the original lead. No inferred stages, consent or delivery are written. Salesforce
contacts require an observed name rather than an invented surname.

Contact claims use profile-local CRM provider/account ID and email; activity claims use the same
account plus event/person. Intents commit before the network call. This prevents Atlas's repeated
checks and campaign tasks in one profile from creating duplicate contacts or notes. It does not
claim global uniqueness across external writers. Uncertain creation can be reconciled with a
fresh exact read proving current contact existence while retaining the original unknown outcome;
it is never blindly retried. Abandoned started intents use the same read-only reconciliation
after the original task owner is fenced; active owner epochs block it. Confirmed failures allow an explicit child retry with original receipts.

CRM failures leave successful sending intact and remain visible as pending updates in Task.
Checks process bounded pending work; finite routines admit the exact CRM and record-keeping tools
through the existing scheduler. CRM-only plan edits advance the prepared provider revision without
pausing or relaunching the queue. Other outreach corrections retain their pause requirements.

Provider contracts were checked against official [HubSpot contacts documentation](https://developers.hubspot.com/blog/a-developers-guide-to-hubspot-crm-objects-contacts-object),
[Salesforce record creation](https://developer.salesforce.com/docs/platform/api-rest/guide/dome-sobject-create.html),
and [Pipedrive Persons API](https://developers.pipedrive.com/docs/api/v1/Persons).
