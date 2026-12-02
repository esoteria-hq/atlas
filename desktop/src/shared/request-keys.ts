// The Client's request keys: one per user intent (a method and its params), made when the request
// is first sent and kept until its answer comes, and for a while after an answer that was lost, so
// a second press, a second window or a Try again sends the same key and the engine runs it once
// (docs/adr/2026-11-09-one-request-key-per-user-intent.md).

/** Where the keys are kept, as one string: the window's `localStorage` (`keptRequestKeys`),
 * shared by every window of the app, so a second window's press of the same intent finds the
 * first's key; null keeps them in memory. */
export interface KeyStore {
  read(): string | null;
  write(value: string): void;
}

/** The key one user intent's requests go under. */
export class RequestKey {
  readonly kind = "request key";
  constructor(readonly value: string) {}
}

/** One user intent: a method (or a command's name) and its params, as one short name. */
export class Intent {
  readonly kind = "intent";
  constructor(readonly name: string) {}
}

/** An intent and the key it goes under, as `keyFor` hands them out. */
export interface Ticket {
  readonly intent: Intent;
  readonly key: RequestKey;
}

/** One request whose answer was lost, and the method it was. */
export interface Lost extends Ticket {
  readonly method: string;
}

/** A key the Client holds for an intent: its method, until when, and whether its answer was lost. */
interface Held {
  key: string;
  method: string;
  until: number;
  lost: boolean;
}

/** How long a key outlives its last send: past any reconnect, short enough that the same press
 * much later is a new intent. */
export const KEPT_MS = 10 * 60_000;

/** The same params in any key order make the same intent. */
function canonical(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(canonical);
  if (value === null || typeof value !== "object") return value;
  const entries = Object.entries(value).filter(([, each]) => each !== undefined);
  return Object.fromEntries(
    entries.sort(([a], [b]) => (a < b ? -1 : 1)).map(([name, each]) => [name, canonical(each)]),
  );
}

/** cyrb53 (bryc, public domain; THIRD_PARTY_NOTICES.md): a short, stable name for params that
 * may be long (a file's chunk). */
function digest(text: string): string {
  let h1 = 0xdeadbeef;
  let h2 = 0x41c6ce57;
  for (let i = 0; i < text.length; i++) {
    const ch = text.charCodeAt(i);
    h1 = Math.imul(h1 ^ ch, 2654435761);
    h2 = Math.imul(h2 ^ ch, 1597334677);
  }
  h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
  h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
  return (4294967296 * (2097151 & h2) + (h1 >>> 0)).toString(36);
}

const isHeld = (value: unknown): value is Held =>
  typeof value === "object" &&
  value !== null &&
  "key" in value &&
  typeof value.key === "string" &&
  "method" in value &&
  typeof value.method === "string" &&
  "until" in value &&
  typeof value.until === "number" &&
  "lost" in value &&
  typeof value.lost === "boolean";

export class RequestKeys {
  private memory: Record<string, Held> = {};

  constructor(
    private readonly store: KeyStore | null,
    private readonly now: () => number = Date.now,
  ) {}

  /** The intent of `method` with `params` and its key: the one held for it, or a new one held
   * from now. Another intent of the same method whose answer was lost is let go: the user moved
   * on, so a switch turned on (answer lost), off, then on again turns on again rather than being
   * answered as the first on was. */
  keyFor(method: string, params: unknown): Ticket {
    const intent = `${method}:${digest(JSON.stringify(canonical(params)))}`;
    const held = Object.fromEntries(
      Object.entries(this.read()).filter(
        ([each, was]) => each === intent || !was.lost || was.method !== method,
      ),
    );
    const key = held[intent]?.key ?? crypto.randomUUID();
    const lost = held[intent]?.lost ?? false;
    held[intent] = { key, method, until: this.now() + KEPT_MS, lost };
    this.write(held);
    return { intent: new Intent(intent), key: new RequestKey(key) };
  }

  /** The engine answered the request sent under the ticket's key: the intent pressed again is
   * a new one, after `repeatMs` (the same press twice in that time is one
   * intent). */
  settled({ intent, key }: Ticket, repeatMs = 0): void {
    const held = this.read();
    const was = held[intent.name];
    if (was?.key !== key.value) return;
    if (repeatMs > 0) held[intent.name] = { ...was, until: this.now() + repeatMs, lost: false };
    this.write(
      Object.fromEntries(
        Object.entries(held).filter(([each]) => each !== intent.name || repeatMs > 0),
      ),
    );
  }

  /** The request's answer was lost: the key stays, so the intent sent again is answered as the
   * first was, and the Client asks whether it landed once connected again. */
  lost({ intent, key }: Ticket): void {
    const held = this.read();
    const was = held[intent.name];
    if (was?.key !== key.value) return;
    held[intent.name] = { ...was, until: this.now() + KEPT_MS, lost: true };
    this.write(held);
  }

  /** The engine hasn't received it yet, but may still: it can be on a socket the Client gave up
   * on that the engine still reads (formal/request_keys). The key stays for its hold, no longer
   * asked about, so the intent pressed again goes under it and runs once whichever comes first. */
  unreceived({ intent, key }: Ticket): void {
    const held = this.read();
    const was = held[intent.name];
    if (was?.key !== key.value) return;
    held[intent.name] = { ...was, until: this.now() + KEPT_MS, lost: false };
    this.write(held);
  }

  /** It landed, or may have (its outcome unknown): the key stays for its hold from now, so the
   * intent pressed again in that time is answered the same and never runs again, but it is no
   * longer asked about. */
  landed({ intent, key }: Ticket): void {
    const held = this.read();
    const was = held[intent.name];
    if (was?.key !== key.value) return;
    held[intent.name] = { ...was, until: this.now() + KEPT_MS, lost: false };
    this.write(held);
  }

  /** The requests whose answers were lost, to ask about. */
  lostKeys(): Lost[] {
    return Object.entries(this.read()).flatMap(([intent, { key, method, lost }]) =>
      lost ? [{ intent: new Intent(intent), key: new RequestKey(key), method }] : [],
    );
  }

  /** Every key held, past ones dropped. */
  private read(): Record<string, Held> {
    let held: Record<string, Held> = this.memory;
    try {
      const saved = this.store?.read();
      if (saved) {
        const parsed: unknown = JSON.parse(saved);
        if (typeof parsed === "object" && parsed !== null)
          held = Object.fromEntries(Object.entries(parsed).filter(([, each]) => isHeld(each)));
      }
    } catch {
      /* A blocked or broken store still keeps this window's keys in memory. */
    }
    const now = this.now();
    return Object.fromEntries(Object.entries(held).filter(([, each]) => each.until >= now));
  }

  private write(held: Record<string, Held>): void {
    this.memory = held;
    try {
      this.store?.write(JSON.stringify(held));
    } catch {
      /* Kept in memory; the engine still answers a key it has once. */
    }
  }
}
