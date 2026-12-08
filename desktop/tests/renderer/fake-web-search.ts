// The fake engine's Settings › Search, as atlas/api/web_search_handlers.py carries it out: a key in
// `takes` is kept (only in `saved`) and picks its provider, any other is refused in the provider's
// words and nothing kept; a provider with no key can't be picked; Remove key forgets it, and
// searches its pick was for go the free way.
import {
  RPC_ERROR_CODES,
  type WebProviderId,
  type WebProviderView,
  type WebSearchView,
} from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

type Handlers = FakeEngine["handlers"];
type Method =
  | "web_search.get"
  | "web_search.choose"
  | "web_search.save_key"
  | "web_search.test_key"
  | "web_search.remove_key";

export const WEB_PROVIDERS: Omit<WebProviderView, "key_from">[] = [
  {
    id: "free",
    name: "DuckDuckGo",
    does: ["search", "pages"],
    about:
      "Free, no key. Searches DuckDuckGo in Atlas's own browser, out of sight, and reads pages with a plain request first.",
    keys_page: null,
  },
  {
    id: "tavily",
    name: "Tavily",
    does: ["search", "pages"],
    about: "Built for AI agents. 1,000 free credits a month.",
    keys_page: "https://app.tavily.com",
  },
  {
    id: "perplexity",
    name: "Perplexity",
    does: ["search"],
    about: "Fast, well-dated results. Pages are read the free way.",
    keys_page: "https://console.perplexity.ai",
  },
  {
    id: "exa",
    name: "Exa",
    does: ["search", "pages"],
    about: "Search that finds pages by meaning, and reads them. $10 of free credit a month.",
    keys_page: "https://dashboard.exa.ai/api-keys",
  },
  {
    id: "brave",
    name: "Brave Search",
    does: ["search"],
    about: "Brave's own independent index. Pages are read the free way.",
    keys_page: "https://api-dashboard.search.brave.com",
  },
  {
    id: "firecrawl",
    name: "Firecrawl",
    does: ["search", "pages"],
    about: "Reads pages that need a browser, and searches. 1,000 free credits a month.",
    keys_page: "https://firecrawl.dev/app/api-keys",
  },
];

export class FakeWebSearch {
  /** The keys the providers take. */
  readonly takes = new Set<string>();
  /** Each provider's key, as the key file keeps it. */
  readonly saved = new Map<WebProviderId, string>();
  picked: WebProviderId | null = null;
  browser = true;

  get view(): WebSearchView {
    const usable =
      this.picked &&
      ((this.picked === "free" && this.browser) ||
        (this.picked !== "free" && this.saved.has(this.picked)));
    return {
      providers: WEB_PROVIDERS.map((each) => ({
        ...each,
        key_from: this.saved.has(each.id) ? "key_file" : null,
      })),
      picked: this.picked,
      in_use: usable ? this.picked : this.browser ? "free" : null,
      browser: this.browser,
    };
  }

  private said(provider: WebProviderId, works: boolean): string {
    const shown = WEB_PROVIDERS.find((each) => each.id === provider);
    return works
      ? `${shown?.name} answered in 0.4 s.`
      : `${shown?.name} refused this key. Copy it again from ${shown?.keys_page}.`;
  }

  readonly handlers: Pick<Handlers, Method> = {
    "web_search.get": (_params, { answer }) => answer(this.view),
    "web_search.choose": ({ provider }, { answer, refuse }) => {
      if (provider !== "free" && !this.saved.has(provider)) {
        const shown = WEB_PROVIDERS.find((each) => each.id === provider)?.name;
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: `Add your ${shown} key first.`,
        });
      }
      this.picked = provider;
      answer(this.view);
    },
    "web_search.save_key": ({ provider, key }, { answer }) => {
      const works = this.takes.has(key.trim());
      if (works) {
        this.saved.set(provider, key.trim());
        this.picked = provider;
      }
      answer({ works, said: this.said(provider, works), search: this.view });
    },
    "web_search.test_key": ({ provider }, { answer }) => {
      const works = this.takes.has(this.saved.get(provider) ?? "");
      answer({ works, said: this.said(provider, works), search: this.view });
    },
    "web_search.remove_key": ({ provider }, { answer }) => {
      this.saved.delete(provider);
      answer(this.view);
    },
  };
}
