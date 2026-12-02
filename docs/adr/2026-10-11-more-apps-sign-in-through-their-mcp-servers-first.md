# More apps sign in through their MCP servers first, their APIs second, a key last

The 29 CRM and prospecting apps old Atlas listed that this Atlas lacked (Attio, Close, folk,
Streak, Nutshell, Copper, Affinity, Day.ai and ActiveCampaign; Hunter, Prospeo, RocketReach,
TheirStack, n8n, Lusha, LeadMagic, Bouncer, Anymail Finder, Dropcontact, Explorium, Store Leads,
Findymail, Tomba, Smartlead, ZeroBounce, SignalHire, Icypeas, FullEnrich and Coresignal) each give
Atlas the whole of what the app offers, reached the way that lets the rep sign in rather than hand
over a key. Most of these vendors offer no sign-in for outside apps on their APIs, only on their
own MCP servers, and most of their terms say not to share keys. So the order is: sign-in through
the vendor's MCP server, else sign-in through its API (Copper, Tomba, and Nutshell if its API takes
the pass), else the rep's key, only where no sign-in exists (Smartlead, ZeroBounce, SignalHire,
Icypeas) or where the MCP server costs the rep credits its API wouldn't (FullEnrich returns at most
10 results after charging for more; Coresignal charges 20 credits for a search its API runs free).
Where sign-in exists only on a thinner MCP server (Anymail Finder, Dropcontact, Explorium, Store
Leads, Findymail), Atlas takes the MCP server's narrower reach; whether that pass also works on the
vendor's API is worth trying once a real account is at hand, since then the rep would get the whole
API without a key.

A connector whose vendor's terms forbid outside apps, or are unclear (ActiveCampaign, Smartlead,
Lusha, SignalHire, ZeroBounce, Dropcontact, Affinity, Day.ai, LeadMagic, Explorium, Bouncer,
FullEnrich), is built and **switched off**: not on the Connectors page until Esoteria has the
vendor's permission in writing. Switching one on is a commit naming that permission and its date.

## Considered options

- **The vendor's API for everything** (`docs/adr/2026-10-10-campaign-tools-through-their-apis-apollo-through-its-mcp.md`
  chose it for the campaign tools). The API is the most complete, but for these vendors it means
  collecting keys their terms forbid sharing, and the bulk and event reasons that decided the
  campaign tools don't apply to chat use.
- **Leaving out vendors whose terms say no**, as old Atlas did after its 2026-09-29 terms audit.
  Rejected: each is built and ready the day its permission arrives.

## Consequences

- MCP sign-in learns Client ID Metadata Documents beside dynamic client registration (Affinity).
- Tools an MCP server exposes that Atlas must never run are refused by name (TheirStack's
  `cancel_subscription`, Lusha's credit top-up, deletes everywhere).
- None of these has been connected to a real account, here or in old Atlas; no live check is
  planned before reps use them.
