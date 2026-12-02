# Sales access excludes administration and purchases

Vendor OAuth write scopes often include deletion, while the rep approved sales work with
deletion, administration and purchasing excluded. Request the approved sales scopes, and enforce
a shared sales-operation policy in discovery and dispatch, including nested Salesforce and
HubSpot arguments; exact review never overrides an exclusion. Keep the policy independent of
network integrations so campaign boundaries use the same decisions, and keep existing grants
valid until the rep reconnects rather than silently expanding them.
