# A self-hosted Atlas picks its web search, and reads a page with a plain request first

Status: accepted (2026-12-07). Amends "Web search without a key goes through the browser" in
`2026-11-30-a-self-hosted-atlas-browses-in-its-own-chrome-on-the-users-computer.md`.

A self-hosted Atlas with no Tavily key searched DuckDuckGo in Atlas's Chrome, which is free, and
then opened every page it read in that same Chrome, one tab at a time. A plain question that
reads four pages spent about 12 s (median of 7) in the browser on the pages alone. The user had
no way to bring a search key of their own: only the server's environment could hold one.

## Decision

- **WebFetch reads a page with one plain request first** (`integrations/plain_pages.py`), from
  the user's own computer, and opens it in Atlas's Chrome only when the page needs a browser:
  - It asks as Atlas, by name (`web_pictures.USER_AGENT`), and only where the site's robots.txt
    lets Atlas in. A robots.txt that answers 4xx lets everyone in; one that answers 5xx, or
    doesn't answer, lets no one in, as Google reads it. Each site's robots.txt is kept an hour;
    one that couldn't be read is asked for again on the next read, so a moment's outage doesn't
    send that site to the browser for the hour.
  - Public https hosts only, every redirect too (`public_address.PublicOnly`), as Atlas's Chrome
    keeps its pages off the user's network.
  - It needs the browser when robots.txt keeps Atlas out, the site answers anything but 200,
    404 or 410, the page isn't HTML or text, the request lands on a sign-in address, a short
    page carries a check's or a sign-in's words, or less than 600 characters come back (a page
    its scripts build). A 404 or 410 is said as such: a browser would get the same.
  - The 10 s limit is the site's; turning a long page into Markdown afterwards doesn't count.
  - It never works around a check: the page goes to the browser, which shows what a person's
    browser would get.
- **WebSearch stays on DuckDuckGo in Atlas's Chrome** when the user picks nothing. Atlas doesn't
  scrape DuckDuckGo's results without the browser: its HTML endpoint answers a plain request with
  a check (HTTP 202) that is there to stop exactly that.
- **Settings › Search lists the free search and five cloud providers** the user turns on with
  their own key: Tavily (search and pages), Perplexity (search), Exa (search and pages), Brave
  Search (search) and Firecrawl (search and pages). The table is `web_providers.PROVIDERS`; each
  is called by its current documented API (`integrations/search_providers.py`). The page uses
  the shared provider card and key sheet, and the keys are kept by the shared provider keys
  (`provider_keys`): in the key file, read before the engine's environment.
  - **Save tries the key** with the provider's own free read where it has one (Tavily's
    `/usage`, Firecrawl's credit usage), else a one-result search. A refused key, an empty
    account, or a key without the provider's prefix is said in plain words and nothing is kept.
    A key that works is kept and that provider is picked.
  - **The pick is `web_search:` in the profile.** Picking a provider with no key is refused.
  - **Pages go to the picked provider when it reads pages**, else the plain request, else
    Atlas's Chrome. A page the provider couldn't read goes the same way.
  - **A provider that fails a search** (a refused key, no credits, too busy) gives way to the
    free search for that one search, and the answer says why.
- **A hosted Atlas keeps the server's keys** and doesn't show the page: what it searches with is
  Atlas's account, not the user's.

## Considered options

- **Read DuckDuckGo's results with a plain request.** About ten times faster, but its human check
  is meant to stop this, and getting past it is evading it.
- **Treat robots.txt as advice and read plainly anyway.** Atlas reads a page because the user
  asked, as a browser would. But a plain request naming Atlas is a crawler by robots.txt's own
  terms, so it keeps out where it is told to, and the page goes to the browser the user's own
  Chrome would be.
- **Perplexity for pages too.** Its Search API answers with snippets of each page, not the page;
  `2026-11-25-web-search-comes-from-perplexity-pages-and-pictures-from-tavily.md` turned it down
  for pages for the same reason.
- **Keep one Chrome warm for every search.** A search's Chrome already starts in about 3 s
  (median of 10 runs) and closes when its run lets go; a browser kept open between chats costs
  the user memory all day for a fraction of that.

## Consequences

- Most public pages read in under a second: 21 of 30 fixed public pages read plainly, median
  0.7 s. A plain question (one search, then its first four results read at once) went from
  14.3 s to 3.8 s end to end, its page reads from 12.1 s to 1.2 s (median of 7 runs a side,
  alternating, on a Mac at a load of 5 to 9); the search itself stays at 2.2 s.
- Page reads fail about as often as before, a little less: of the 30 pages read twice, Chrome
  alone gave no text for 9 of 60, plain first then Chrome for 6 of 60. What's left is mostly a
  Cloudflare check Atlas doesn't get past (Stack Overflow, Crunchbase) and Chrome's capture
  giving up on a page whose frames keep changing (AP News, Reuters).
- A provider's key costs the user on their own account. A provider changing its API breaks only
  that provider; the recorded answers in the tests are what each documented on 2026-12-07.
- A key set in the engine's environment, not the key file, can't be removed from Settings.
