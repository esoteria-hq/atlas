// Web pages Atlas made, served sealed for the side pane's frame
// (docs/adr/2026-10-12-web-page-previews-run-sealed.md).
import { createHash, randomUUID } from "node:crypto";
import { isRecord } from "../shared/narrow";
import { pagesEdge } from "../preload/edges/pages";
import { answer } from "./answer";

export const SEALED_SCHEME = "atlas-page";
/** An MCP App's page is addressed apart from the pages Atlas made (a Canvas, a web page), so main
 * knows a view's frame by its address alone (`view-keys.ts`). */
const APP_PAGE = "app-";

export const isAppPage = (url: string): boolean => url.startsWith(`${SEALED_SCHEME}://${APP_PAGE}`);

const POLICY = [
  "default-src 'none'",
  "script-src 'unsafe-inline'",
  "style-src 'unsafe-inline'",
  "img-src data: blob:",
  "font-src data:",
  "media-src data: blob:",
  "form-action 'none'",
  "base-uri 'none'",
  // WebRTC reaches out past connect-src (a STUN lookup), so it is blocked on its own.
  "webrtc 'block'",
].join("; ");

/** The most a page may be, and the most kept at once (the oldest goes first). */
const MOST_BYTES = 5 * 1024 * 1024;
const MOST_PAGES = 16;
const MOST_LOADED_APP_PAGES = 64;
const APP_WAIT_MS = 5 * 60_000;

/** The https origins an MCP App declared (its `_meta.ui.csp`): those it reaches, and those its
 * scripts, styles, pictures, fonts and media load from. */
export interface AppOrigins {
  connect: readonly string[];
  resource: readonly string[];
}

const isStrings = (value: unknown): value is string[] =>
  Array.isArray(value) && value.every((each) => typeof each === "string");

export const isAppOrigins = (value: unknown): value is AppOrigins =>
  isRecord(value) && isStrings(value["connect"]) && isStrings(value["resource"]);

const ORIGIN = /^https:\/\/(\*\.)?[a-z0-9-]+(\.[a-z0-9-]+)+(:[0-9]{1,5})?$/;
const MOST_ORIGINS = 20;

const kept = (origins: readonly string[]): string[] =>
  [...new Set(origins.filter((origin) => ORIGIN.test(origin)))].slice(0, MOST_ORIGINS);

// Opened to exactly the origins an MCP App declared, checked again here
// (docs/adr/2026-11-02-mcp-app-cards-run-sealed-and-call-back-through-the-engine.md).
function appPolicy({ connect, resource }: AppOrigins): string {
  const from = kept(resource);
  const reach = kept(connect);
  const plus = (...base: string[]) => [...base, ...from].join(" ");
  return [
    "default-src 'none'",
    `script-src ${plus("'unsafe-inline'")}`,
    `style-src ${plus("'unsafe-inline'")}`,
    `img-src ${plus("data:", "blob:")}`,
    `font-src ${plus("data:")}`,
    `media-src ${plus("data:", "blob:")}`,
    ...(reach.length ? [`connect-src ${reach.join(" ")}`] : []),
    "frame-src 'none'",
    "form-action 'none'",
    "base-uri 'none'",
    "webrtc 'block'",
  ].join("; ");
}

type Page = { html: string; policy: string };
type AppPage = Page & { waiting: number; since: number };

export class SealedPages {
  private readonly pages = new Map<string, Page>();
  private readonly apps = new Map<string, AppPage>();
  private readonly newId: () => string;
  private readonly now: () => number;

  constructor({
    newId = randomUUID,
    now = Date.now,
  }: { newId?: () => string; now?: () => number } = {}) {
    this.newId = newId;
    this.now = now;
  }

  /** Keeps `html` and gives the address its frame loads. */
  serve(html: string): string {
    tooLarge(html);
    const id = this.newId();
    this.pages.set(id, { html, policy: POLICY });
    for (const oldest of this.pages.keys()) {
      if (this.pages.size <= MOST_PAGES) break;
      this.pages.delete(oldest);
    }
    return `${SEALED_SCHEME}://${id}/`;
  }

  /** Keeps an MCP App's `html` under the sealed policy opened to the origins it declared, on an
   * address of its content, so every card of one app shares it; each call is one frame to load. */
  serveApp(html: string, origins: AppOrigins): string {
    tooLarge(html);
    const policy = appPolicy(origins);
    const id =
      APP_PAGE +
      createHash("sha256").update(policy).update("\n").update(html).digest("hex").slice(0, 32);
    this.expire();
    const page = this.apps.get(id);
    this.apps.delete(id);
    this.apps.set(id, { html, policy, waiting: (page?.waiting ?? 0) + 1, since: this.now() });
    return `${SEALED_SCHEME}://${id}/`;
  }

  respond(url: string): Response {
    const { id, root } = whereIn(url);
    const page = this.pages.get(id) ?? this.loaded(id, root);
    if (page === undefined) return new Response("Not found", { status: 404 });
    return new Response(page.html, {
      headers: {
        "Content-Type": "text/html; charset=utf-8",
        "Content-Security-Policy": page.policy,
        "X-Content-Type-Options": "nosniff",
      },
    });
  }

  private loaded(id: string, root: boolean): Page | undefined {
    const page = this.apps.get(id);
    if (page === undefined) return undefined;
    if (root && page.waiting > 0) {
      page.waiting -= 1;
      this.apps.delete(id);
      this.apps.set(id, page);
      this.dropLoaded();
    }
    return page;
  }

  private dropLoaded(): void {
    let loaded = [...this.apps.values()].filter((page) => page.waiting === 0).length;
    for (const [key, page] of this.apps) {
      if (loaded <= MOST_LOADED_APP_PAGES) break;
      if (page.waiting > 0) continue;
      this.apps.delete(key);
      loaded -= 1;
    }
  }

  private expire(): void {
    const before = this.now() - APP_WAIT_MS;
    for (const [key, page] of this.apps) {
      if (page.waiting > 0 && page.since < before) this.apps.delete(key);
    }
  }
}

function tooLarge(html: string): void {
  if (Buffer.byteLength(html) > MOST_BYTES) throw new Error("This page is too large to preview.");
}

const whereIn = (url: string): { id: string; root: boolean } => {
  try {
    const parsed = new URL(url);
    return parsed.protocol === `${SEALED_SCHEME}:`
      ? { id: parsed.hostname, root: parsed.pathname === "/" || parsed.pathname === "" }
      : { id: "", root: false };
  } catch {
    return { id: "", root: false };
  }
};

export function answerPages(pages: SealedPages): void {
  answer(pagesEdge, {
    serve: (_event, html: string) => pages.serve(html),
    serveApp: (_event, html: unknown, origins: unknown) => {
      if (typeof html !== "string" || !isAppOrigins(origins))
        throw new Error("This app can't be shown.");
      return pages.serveApp(html, origins);
    },
  });
}
