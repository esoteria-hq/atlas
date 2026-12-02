# Messaging callbacks use fixed connection routing

Twilio SMS and WhatsApp Business need inbound and delivery evidence without a desktop bearer
token. Extend the existing bounded callback relay only for opaque registered Twilio POST and
WhatsApp Business GET/POST routes: the gateway selects the fixed Profile from its registry,
and the trusted engine verifies the provider signature or Meta challenge against that exact
connection and its selected assets. Request content never chooses the Profile or account.

This trades explicit public-route registration and provider-side setup for isolated callback
authority. Callback credentials remain private; setup returns only callback instructions and
Meta's one-time verification token. Durable authenticated evidence supports reads and replay
protection; receiving it does not authorize an automatic reply, new routine sources or other work.
Other paths and methods retain ordinary authentication and desktop-version rules. This extends
[the existing source-callback decision](2026-10-15-source-callbacks-use-fixed-profile-routing.md).
