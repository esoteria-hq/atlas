# The sign-in page of an app at the rep's own address opens at the host the engine named

The desktop's main process opens only a provider's sign-in page in the rep's browser: an https
page, with no name or password in it, on one of a fixed list of hosts, one entry per provider
(`desktop/src/main/sign-in.ts`), so a renderer that went wrong can't send the rep anywhere else.
n8n and ActiveCampaign live at each rep's own address (their n8n instance, cloud or self-hosted;
their ActiveCampaign account), and so does the page they sign in on, so no fixed list can name it.

So an app at the rep's own address has no fixed hosts (`"own_address"` in the list), and its
sign-in opens only the one host the engine named for it. `connection.start` takes the rep's address
(`settings.address`), refuses it in words unless it is https on a public host (never `localhost`,
a one-label name, or an address in a private, loopback, link-local, shared or reserved range, and
never a name that answers one: `atlas.integrations.public_address`), signs in there, and answers
with the consent page and the host it is on (`sign_in_host`). The renderer passes that host with
the app's id (`window.atlas.openSignIn(url, {provider, host})`), and main opens the page only when
the app is one at the rep's own address, the page is on exactly that host, the host could be
public, and every address main itself looks it up to is public.

On the engine's side the same boundary holds for every request: an app at the rep's own address
has an HTTP client that sends nothing but https to public hosts, each name looked up first
(`PublicOnly`), so neither the rep's address nor whatever that server's sign-in metadata names
can reach inside the server's network (its own loopback, the cloud's metadata address, another
rep's engine). A registration is kept for each app and address, so two instances never share a
client.

## Considered options

- **A host pattern per app** (`*.app.n8n.cloud`, `*.activehosted.com`). Rejected: a self-hosted
  n8n is on its company's own domain, and ActiveCampaign accounts may use their own.
- **Main asking the engine which host it expects** (by the sign-in's state). Rejected: the
  renderer holds the engine's token and can start a sign-in at any address it likes, so the
  engine's answer would confirm nothing main can't check itself; the bound is what the engine
  and main both refuse: anything not https on a public host.
- **Opening any https page for these apps.** Rejected: main could then be asked to open a page
  on the rep's own network (a router's admin page), which the public-host check stops.

## Consequences

- A renderer that went wrong can open a page on a public https host of its choosing, but only as
  the sign-in of n8n or ActiveCampaign, one host at a time, never on this computer or the rep's
  network. Every other provider's page still opens only on its fixed hosts.
- The engine looks a name up, then connects: a name that answers a public address to the look-up
  and a private one a moment later (DNS rebinding) isn't stopped by the look-up, and what it
  would reach still has to accept the rep's sign-in.
