# ActiveCampaign prepared task procedure

## Availability and account

This provider is disabled. The lists below describe prepared definitions, not an authenticated
server or a promise that these actions are currently available. Stop at the runtime refusal.
When a supported release enables it, use discovery to resolve the requested account and exact
current contracts. Helpers inherit the task's accounts; routines require accepted sources;
Compose keeps its read-only boundary. Connecting an account starts no monitoring.

## Defined reads

The app table names these reads. For MCP, the live server must also list the exact tool.
For REST, the shipped catalogue supplies its required parameters and body schema.

- `list_contacts`
- `get_contact`
- `list_tags`
- `get_tag`
- `list_lists`
- `get_list`
- `list_contact_custom_fields`
- `get_contact_custom_field`
- `list_contact_field_values`
- `get_contact_field_value`
- `list_campaigns`
- `get_campaign`
- `get_campaign_links`
- `get_campaign_messages`
- `list_automations`
- `list_contact_automations`
- `get_contact_automation`
- `list_deals`
- `get_deal`
- `list_deal_pipelines`
- `get_deal_pipeline`
- `list_deal_activities`
- `list_email_activities`
- `list_custom_object_schemas`
- `list_custom_object_records`

## Procedure after supported activation

1. Discover the task's supported operation and current schema. Read the target and its native
   identifiers before preparing a change. If several eligible accounts remain ambiguous, ask
   which account; keep that connection on later calls.
2. Follow returned pagination cursors and asynchronous job identifiers. Separate empty, partial,
   queued, failed and completed results. Respect rate-limit responses and bounded retries.
3. Requested research may consume vendor credits after runtime scope checks. Credit balances
   and plan entitlements do not grant purchases or permission to send.
4. Sending, enrollment that can send and launches retain their exact action review. Other
   changes obey current runtime classification; exclusions remain refused after any review.
5. Read back the changed target or retain an authoritative completion receipt. Reconcile an
   uncertain change before retrying. Report reconnect, insufficient permission, unavailable
   plan feature and missing resource access as their actual distinct failures.

## Defined actions requiring launch review

- `add_contact_to_automation`
- `send_campaign`
- `schedule_campaign`
- `send_broadcast`
- `schedule_broadcast`
