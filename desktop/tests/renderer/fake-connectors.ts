// A fake of what Atlas can reach, behind the Connectors sources; every change is recorded and kept.
import type {
  Connector,
  ConnectorAccess,
  ConnectorCopy,
  ConnectorIdentity,
  ConnectorIssue,
  ConnectorsApi,
  ShelfMeta,
} from "../../src/renderer/api/connectors";

export const SHELVES: ShelfMeta[] = [
  { id: "mail_and_calendar", name: "Mail", icon: "mail" },
  { id: "docs", name: "Notes and chat", icon: "pen" },
  { id: "meetings", name: "Meetings", icon: "headset" },
  { id: "crm", name: "CRM", icon: "crm" },
];

export type ConnectorSeed = Partial<Connector> &
  Pick<Connector, "id" | "name" | "shelf"> &
  ConnectorCopy &
  ConnectorIdentity &
  ConnectorAccess &
  ConnectorIssue & {
    readAt?: string | null;
    found?: string | null;
    selectedRepositories?: number;
  };

/** A connector to add, signed in to by its own name, unless the test says otherwise. */
export const connector = ({
  glyph,
  why,
  purpose,
  mayDraft,
  connector: connectorKey,
  account,
  connectedBy,
  workspace,
  member,
  products,
  answers,
  readAt,
  found,
  spine,
  selectedRepositories,
  note,
  problem,
  signOut,
  blockedProducts,
  signInProblem,
  copy,
  identity,
  access,
  issue,
  ...over
}: ConnectorSeed): Connector => {
  const mergedCopy: ConnectorCopy = {
    ...copy,
    ...(glyph !== undefined ? { glyph } : {}),
    ...(why !== undefined ? { why } : {}),
    ...(purpose !== undefined ? { purpose } : {}),
    ...(mayDraft !== undefined ? { mayDraft } : {}),
  };
  const mergedIdentity: ConnectorIdentity = {
    ...identity,
    ...(connectorKey !== undefined ? { connector: connectorKey } : {}),
    ...(account !== undefined ? { account } : {}),
    ...(connectedBy !== undefined ? { connectedBy } : {}),
    ...(workspace !== undefined ? { workspace } : {}),
    ...(member !== undefined ? { member } : {}),
  };
  const mergedRead = {
    ...access?.read,
    ...(readAt !== undefined ? { at: readAt } : {}),
    ...(found !== undefined ? { found } : {}),
  };
  const mergedAccess: ConnectorAccess = {
    ...access,
    ...(products !== undefined ? { products } : {}),
    ...(answers !== undefined ? { answers } : {}),
    ...(Object.keys(mergedRead).length ? { read: mergedRead } : {}),
    ...(selectedRepositories !== undefined
      ? { scope: { kind: "github" as const, selectedRepositories } }
      : {}),
    ...(spine !== undefined ? { spine } : {}),
  };
  const mergedIssue: ConnectorIssue = {
    ...issue,
    ...(note !== undefined ? { note } : {}),
    ...(problem !== undefined ? { problem } : {}),
    ...(signOut !== undefined ? { signOut } : {}),
    ...(blockedProducts !== undefined ? { blockedProducts } : {}),
    ...(signInProblem !== undefined ? { signInProblem } : {}),
  };
  return {
    monogram: over.name.slice(0, 2).toUpperCase(),
    what: `${over.name}, read by Atlas.`,
    reads: "what you share",
    status: "off",
    connect: { kind: "signIn", provider: over.name },
    ...over,
    ...(Object.keys(mergedCopy).length ? { copy: mergedCopy } : {}),
    ...(Object.keys(mergedIdentity).length ? { identity: mergedIdentity } : {}),
    ...(Object.keys(mergedAccess).length ? { access: mergedAccess } : {}),
    ...(Object.keys(mergedIssue).length ? { issue: mergedIssue } : {}),
  };
};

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

  connectors: Connector[];

  constructor(
    connectors: ConnectorSeed[],
    public shelves: ShelfMeta[] = SHELVES,
  ) {
    this.connectors = connectors.map(connector);
  }

  /** The sign-in under way finishes in the user's browser, as the account given, if any. */
  land(account: string | null = null) {
    this.landing?.(account);
  }

  get sources(): Partial<ConnectorsApi> {
    return {
      connectors: async () => {
        if (this.failing) throw new Error("Atlas can't be reached");
        return { shelves: this.shelves, connectors: this.connectors };
      },
      signInTo: (id, signal) => this.signIn(`sign in ${id}`, id, signal),
      switchAccount: (id, signal, read) =>
        this.signIn(read === "delete" ? `switch ${id} and delete` : `switch ${id}`, id, signal),
      connectWithKey: async (id, values) => {
        this.calls.push(`key ${id} ${Object.values(values).join(" ")}`);
        if (Object.values(values).join("") !== this.keys.get(id))
          return {
            refused: "That key wasn't accepted. Check it was copied whole, then try again.",
          };
        this.connected(id, null);
        return { connected: id };
      },
      disconnect: async (id, read) => {
        this.calls.push(read === "delete" ? `disconnect ${id} and delete` : `disconnect ${id}`);
        this.connectors = this.connectors.map((c) =>
          c.id === id
            ? {
                ...c,
                status: "off",
                identity: { ...c.identity, account: null },
                access: { ...c.access, read: { ...c.access?.read, at: null } },
              }
            : c,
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
      c.id === id
        ? {
            ...c,
            status: "on",
            issue: { ...c.issue, note: null },
            identity: { ...c.identity, account: account ?? c.identity?.account ?? null },
          }
        : c,
    );
  }
}
