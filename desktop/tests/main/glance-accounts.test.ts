// The user's connected accounts as Glances follow them on Compose's connection: read when it opens
// and on each `connections.changed`, the latest answer kept, none connected until the engine says.
import { describe, expect, it } from "vitest";
import type { ConnectionListResult, ConnectionView } from "../../src/contract/generated";
import type { ConnectionState } from "../../src/shared/engine-client";
import {
  type AccountsLine,
  followConnectedAccounts,
  UNREAD,
} from "../../src/main/glances/app-accounts";

const account = (provider: ConnectionView["provider"], address: string): ConnectionView => ({
  id: `${provider}-${address}`,
  provider,
  address,
  name: "",
  state: "connected",
  products: [],
  problem: null,
  workspace: null,
  crm_account: null,
  settings: {},
  notice: null,
  connected_by: null,
});

/** Compose's connection, answering each `connection.list` when the test says. */
class FakeLine implements AccountsLine {
  state: ConnectionState = "connecting";
  asked: { answer(result: ConnectionListResult): void; fail(): void }[] = [];
  private readonly states = new Set<(state: ConnectionState) => void>();
  private readonly changes = new Set<() => void>();

  request(): Promise<ConnectionListResult> {
    return new Promise((resolve, reject) =>
      this.asked.push({
        answer: resolve,
        fail: () => reject(new Error("the engine went away")),
      }),
    );
  }

  onState(listener: (state: ConnectionState) => void): () => void {
    this.states.add(listener);
    return () => this.states.delete(listener);
  }

  onProfileEvent(_type: "connections.changed", listener: () => void): () => void {
    this.changes.add(listener);
    return () => this.changes.delete(listener);
  }

  open(): void {
    this.state = "open";
    for (const listener of this.states) listener("open");
  }

  connectionsChanged(): void {
    for (const listener of this.changes) listener();
  }
}

const listed = (...connections: ConnectionView[]): ConnectionListResult => ({
  connections,
  providers: [],
  sign_in_problem: null,
});
const settle = () => new Promise((resolve) => setImmediate(resolve));

describe("the user's connected accounts, as Glances follow them", () => {
  it("knows none until the engine answers, then each account's address by its app", async () => {
    const line = new FakeLine();
    const accounts = followConnectedAccounts(line);
    expect(accounts.current()).toBe(UNREAD);

    line.open();
    line.asked[0]?.answer(
      listed(account("google", "Dana@Northwind.example"), account("slack", "dana@acme.io")),
    );
    await settle();

    expect(accounts.current()).toEqual(
      new Map([
        ["google", new Set(["dana@northwind.example"])],
        ["slack", new Set(["dana@acme.io"])],
      ]),
    );
  });

  it("knows each account's workspace by its id and address and its CRM account by its id", async () => {
    const line = new FakeLine();
    line.state = "open";
    const accounts = followConnectedAccounts(line);
    line.asked[0]?.answer(
      listed(
        {
          ...account("slack", "dana@acme.io"),
          workspace: { id: "T0ACME", name: "Acme", address: "acme.slack.com" },
        },
        { ...account("hubspot", "dana@acme.io"), crm_account: { id: "4512345", name: "acme.io" } },
        account("github", "dana"),
        {
          ...account("linear", "dana@acme.io"),
          workspace: { id: "org-one", name: "Acme", address: "acme" },
        },
      ),
    );
    await settle();

    expect(accounts.current()).toEqual(
      new Map([
        ["slack", new Set(["dana@acme.io", "t0acme", "acme.slack.com"])],
        ["hubspot", new Set(["dana@acme.io", "4512345"])],
        ["github", new Set(["dana"])],
        ["linear", new Set(["dana@acme.io", "org-one", "acme"])],
      ]),
    );
  });

  it("reads again when the connections change, so a removed account no longer counts", async () => {
    const line = new FakeLine();
    line.state = "open";
    const accounts = followConnectedAccounts(line);
    line.asked[0]?.answer(listed(account("google", "dana@northwind.example")));
    await settle();

    line.connectionsChanged();
    line.asked[1]?.answer(listed());
    await settle();

    expect(accounts.current()).toEqual(new Map());
  });

  it("keeps only the latest read's answer, and none known when it fails", async () => {
    const line = new FakeLine();
    line.state = "open";
    const accounts = followConnectedAccounts(line);
    line.connectionsChanged();

    line.asked[1]?.answer(listed());
    line.asked[0]?.answer(listed(account("google", "dana@northwind.example")));
    await settle();
    expect(accounts.current()).toEqual(new Map());
    expect(accounts.current()).not.toBe(UNREAD);

    line.connectionsChanged();
    line.asked[2]?.answer(listed(account("google", "dana@northwind.example")));
    await settle();
    line.connectionsChanged();
    line.asked[3]?.fail();
    await settle();
    expect(accounts.current()).toBe(UNREAD);
  });

  it("stops reading once stopped", () => {
    const line = new FakeLine();
    const accounts = followConnectedAccounts(line);
    accounts.stop();

    line.open();
    line.connectionsChanged();

    expect(line.asked).toEqual([]);
  });
});
