// The pages a Glance was lately kept of, so a read adding nothing is dropped on the Mac: the same
// page within 10 minutes, or one whose words are at least 98% the same (Jaccard over sets of
// words).

export const SAME_PAGE_MS = 10 * 60_000;
export const MOST_PAGES = 100;
const NEAR_COPY = 0.98;

export interface PageRead {
  app: string;
  title?: string;
  url?: string;
  text: string;
}

export class KeptPages {
  private readonly pages = new Map<string, { at: number; words: ReadonlySet<string> }>();

  /** Whether this read adds something to its page's last kept one; if so, it is remembered as
   * that page's last kept read. `now` in milliseconds. */
  adds(read: PageRead, now: number): boolean {
    const page = JSON.stringify([read.app, normalizeTitle(read.title ?? ""), read.url ?? ""]);
    const words = wordsOf(read.text);
    const last = this.pages.get(page);
    if (last && (now - last.at < SAME_PAGE_MS || likeness(last.words, words) >= NEAR_COPY))
      return false;
    this.pages.delete(page);
    this.pages.set(page, { at: now, words });
    const oldest = this.pages.keys().next();
    if (this.pages.size > MOST_PAGES && !oldest.done) this.pages.delete(oldest.value);
    return true;
  }
}

/** Strips dynamic unread/badge counts (e.g. "(3) Slack", "[12] Inbox") from a window title. */
function normalizeTitle(title: string): string {
  return title
    .replace(/^(?:[•·*]\s*|\(\s*\d+\+?\s*\)\s*|\[\s*\d+\+?\s*\]\s*)+/, "")
    .replace(/\s*\(\d+\+?\s*(?:unread|new|messages?)\)/gi, "")
    .replace(/(\S)\s*\(\d+\+?\)\s*(?=[-—|·])/g, "$1 ")
    .replace(/\s+/g, " ")
    .trim();
}

function wordsOf(text: string): ReadonlySet<string> {
  return new Set(text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? []);
}

/** Jaccard: the words both share over the words either has; two empty texts are alike. */
function likeness(a: ReadonlySet<string>, b: ReadonlySet<string>): number {
  let shared = 0;
  for (const word of a) if (b.has(word)) shared += 1;
  const either = a.size + b.size - shared;
  return either === 0 ? 1 : shared / either;
}
