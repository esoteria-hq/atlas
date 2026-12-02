# Slack task procedures

## Find and summarize

Resolve the workspace and channel/person. Search with precise terms and time bounds, read the relevant complete thread, then summarize with message links and distinguish statements from proposed actions.

## Message or reply

Resolve the exact channel/recipient and thread timestamp. Draft the requested text, include supported attachments, and use DraftExternalMessage with its existing review. Confirm the returned channel/message identity; an uncertain send must not be repeated.

## Structured content

Use only formatting and attachment inputs accepted by the current tool schema. Block Kit app building and Slack CLI development are separate developer workflows, not requirements for connected user messaging.
