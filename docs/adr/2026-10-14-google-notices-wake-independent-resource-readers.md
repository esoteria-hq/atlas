# Google notices wake independent resource readers

Google callbacks acknowledge authenticated resource changes durably, then wake the selected
account's independent source cursor; notification previews never become Atlas evidence or
execution permission. Gmail verifies Google's signed Pub/Sub audience and service account,
while Calendar and Drive verify protected per-channel tokens and resource identities. A durable
wake generation prevents a callback arriving during a read from being overwritten by the next
check time; scoped Chat and Meet checks expose their incomplete coverage instead of claiming
uninstalled Workspace Events subscriptions.
