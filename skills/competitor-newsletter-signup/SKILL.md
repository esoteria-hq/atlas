---
name: competitor-newsletter-signup
description: "Use to get a competitor's research identity onto their newsletter, blog updates, product updates and waitlists, under a neutral research alias."
---

# Subscribe

The dossiers are a folder, `dossiers/`, in the Project selected for this work (project_list): one folder per competitor, `_us/` for the user's own company. With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for it.

## Inputs
Competitor, research identity, optional list of specific signups.

The research identity is the inbox of the user's AgentMail connection (the using-agentmail skill); with none connected, offer its Connect card (AskToConnect) once. That is one inbox, so it is one research identity for every competitor; making one inbox per competitor:

Atlas can't do this step yet: AgentMail operations beyond one inbox's mail.
## Steps
1. Find every subscription surface on their site: newsletter form, blog subscribe, product updates, changelog RSS or email, waitlists, webinar lists. Also check the footer and the docs site.
2. For each: have a computerUse Subagent through Task submit the research identity in the cloud computer's browser; each form goes out through its card (ProposeElementClick). If a form needs a name, use the research alias. If it needs a company, use "<Company> Research". The research alias is a neutral two-word alias plus "Research", for example "Northwind Research", made once and reused across competitors so it looks like one small research shop. It never exposes the user's company or a person and never claims to be a customer. Tell the user once: "Your research identities appear as <alias> Research." The user can override the alias.
3. Check the identity's inbox (the AgentMail connection) for confirmation emails on this turn and again on the next pulse (do not block waiting). Click confirm links when mail arrives, confirmations are allowed; never reply to marketing.
4. Record in dossiers/<competitor>/subscriptions.md: source, date, confirmed yes/no.
5. Report one line per subscription.

## Never
Subscribe the user's personal address. Reply to a welcome email. Sign up for a paid list.
