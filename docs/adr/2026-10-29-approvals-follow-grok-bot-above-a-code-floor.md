# Approvals follow Grok Bot above a code floor

Atlas puts every send, share and booking on a review card, so a user who asked for it in chat, or
said yes in chat, still has to approve it again; the skills imported from Grok Bot assume the
opposite ("ask, get a yes, then click"). The developer decided on 2026-10-29 that approvals work
like Grok Bot's: the user's request or a yes in chat authorizes everyday actions, and per-account
action levels, the user's rule sentences and Auto Review decide when a card is shown (the Skills
Spec Sheet's Approvals tab, rows 1–6). A floor stays in code whatever a rule, a yes or a model
says: money (purchases, payments, subscriptions), destructive deletes, access changes and sends to
many people (campaigns, more than 10 recipients) always get a card, and a spoken approve still
can't confirm money. Until that work ships, the code and AGENTS.md keep today's cards; the rule
file changes together with the code so it never describes behaviour Atlas doesn't have. That
change supersedes `docs/adr/2026-10-15-requests-authorize-ordinary-work.md` and amends AGENTS.md's
outbound-send invariant.
