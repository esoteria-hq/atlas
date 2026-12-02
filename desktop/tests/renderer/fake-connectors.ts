// A fake of what Atlas can reach, behind the Connectors sources: the connectors by shelf and where
// each stands, a sign-in the test lands when it chooses (as an account, or none said), a pasted key
// checked against the one the fake takes, a disconnect, and an Atlas that takes no files directly
// (else a CSV and LinkedIn's file go to the fake engine: fake-rolodex.ts, fake-linkedin.ts). Every
// change is recorded and kept, so the page reads it back as it would from Atlas.
import type { Connector, ConnectorShelf } from "../../src/renderer/api/connectors";
import type { AtlasSources } from "../../src/renderer/api/sources";

export const SHELVES: ConnectorShelf[] = [
  { id: "mail_and_calendar", name: "Mail", icon: "mail" },
  { id: "docs", name: "Notes and chat", icon: "pen" },
  { id: "meetings", name: "Meetings", icon: "headset" },
  { id: "crm", name: "CRM", icon: "crm" },
];

/** A connector to add, signed in to by its own name, unless the test says otherwise. */
export const connector = (
  over: Partial<Connector> & Pick<Connector, "id" | "name" | "shelf">,
): Connector => ({
  monogram: over.name.slice(0, 2).toUpperCase(),
  what: `${over.name}, read by Atlas.`,
  reads: "what you share",
  status: "off",
  connect: { kind: "signIn", provider: over.name },
  ...over,
});

export class FakeConnectors {
  /** Every connect, disconnect and file asked for, in order. */
  readonly calls: string[] = [];
  /** True makes every read fail, as when Atlas can't be reached. */
  failing = false;
  /** The key each tool takes; any other is refused in the tool's words. */
  readonly keys = new Map<string, string>();
  /** False: this Atlas takes no files directly (else the fake engine says which it takes). */
  takesFiles = true;
  private landing: ((account: string | null) => void) | null = null;

  constructor(
    public connectors: Connector[],
    public shelves: ConnectorShelf[] = SHELVES,
  ) {}

  /** The sign-in under way finishes in the rep's browser, as the account given, if any. */
  land(account: string | null = null) {
    this.landing?.(account);
  }

  get sources(): Partial<AtlasSources> {
    return {
      connectors: async () => {
        if (this.failing) throw new Error("Atlas can't be reached");
        return { shelves: this.shelves, connectors: this.connectors };
      },
      signInTo: (id, signal) => this.signIn(`sign in ${id}`, id, signal),
      switchAccount: (id, signal) => this.signIn(`switch ${id}`, id, signal),
      connectWithKey: async (id, values) => {
        this.calls.push(`key ${id} ${Object.values(values).join(" ")}`);
        if (Object.values(values).join("") !== this.keys.get(id))
          return {
            refused: "That key wasn't accepted. Check it was copied whole, then try again.",
          };
        this.connected(id, null);
        return { connected: id };
      },
      disconnect: async (id) => {
        this.calls.push(`disconnect ${id}`);
        this.connectors = this.connectors.map((c) =>
          c.id === id ? { ...c, status: "off", account: null, readAt: null } : c,
        );
      },
      ...(this.takesFiles ? {} : { waysIn: async () => ({ csv: false, linkedIn: null }) }),
    };
  }

  private signIn(call: string, id: string, signal: AbortSignal) {
    this.calls.push(call);
    return new Promise<string | null>((resolve, reject) => {
      this.landing = (account) => {
        this.connected(id, account);
        resolve(account);
      };
      signal.addEventListener("abort", () => reject(new Error("Gave up waiting")));
    });
  }

  private connected(id: string, account: string | null) {
    this.connectors = this.connectors.map((c) =>
      c.id === id ? { ...c, status: "on", note: null, account: account ?? c.account } : c,
    );
  }
}
