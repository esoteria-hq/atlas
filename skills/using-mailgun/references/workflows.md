# Domain workflows

- Sending health / preflight: inspect domain state and required DNS records, compare recent
  accepted/delivered/failed events and check suppressions for the intended recipients. Do not
  conclude a domain is healthy from a single successful response.
- Missing email / deliverability triage: filter events by recipient and message ID/time window;
  distinguish accepted, delivered, temporary failure and permanent failure. Preserve event IDs
  and timestamps. A recipient's spam folder cannot be verified through delivery events.
- Bounces: inspect the recipient's bounce record and recent failed events. Explain SMTP codes
  and sample size; distinguish temporary deferrals from permanent failures. No suppression removal.
- Engagement / post-send analysis: use events and domain statistics for the same time range,
  state denominators and tracking limits. Opens/clicks can be automated and are not proof of intent.
- Domain onboarding: read get_domain and its sending/receiving DNS records; explain required
  changes for the domain admin. Atlas does not edit DNS or start a domain verification mutation.
- Template QA: read template/version, inspect variable names and defaults, create a new version
  only when asked, then verify it. Preview the final content before an actual message send.
- Inbound troubleshooting: inspect receiving DNS from get_domain and describe the evidence.
  Account-wide route inspection requires a separate account-scoped integration and is not offered
  by this domain-bound connection.
- Cross-domain reporting: connect and select each authorized domain separately; compare the
  same period and metrics. Do not use the API key to query unconnected domains.
- Address validation: this sending API connection does not include Mailgun Validate, which uses
  another API/product. Do not claim an address was validated from a suppression lookup.
- Platform/MCP troubleshooting: Atlas uses HTTPS API operations, not the recovered package's
  local npx MCP runtime. For invalid keys or wrong regions, reconnect in Connectors. Never install
  its MCP server or put credentials in a model-controlled command.

These original Atlas procedures adapt the 15 recovered workflow families recorded in
`.scratch/api-connector-catalog/connectors/mailgun-cursor.md`; unsupported product/runtime
features remain explicit rather than being exposed as non-working tools.
