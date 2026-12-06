// R144 (D-c3, RULINGS-R5-VERDICT gate walk): when the cards' read has failed, Needs you says so
// (`Atlas couldn't read its cards.`), whatever else it still holds, and draws under it what it does
// hold: a blank page is never an answer.
import { act, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { eventually } from "./eventually";
import { FakeEngine } from "./fake-engine";
import { tellEach } from "./fake-socket";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { openMainWindow, railTo } from "./open-main-window";

const ACCOUNT = "dana@northwind.io";

/** A post whose send failed: a stuck card the approvals read still holds. */
const POST: ApprovalCard = {
  ...structuredClone(PRICING_DRAFT),
  id: "card-post",
  kind: "slack.send",
  account: ACCOUNT,
  place: "approvals",
  summary: "Slack to #deals: Globex renewal note",
  heading: "Post in #deals",
  status: "failed",
  stuck: true,
  problem: "Slack isn't connected any more.",
  email: null,
  slack: {
    workspace: "Northwind",
    workspace_address: "northwind.slack.com",
    destination: {
      channel_id: "C0DEALS",
      label: "#deals",
      kind: "channel",
      shared: false,
      members: 6,
    },
    thread: null,
    text: "Globex renewal: terms sent to Marcus.",
    markup: "Globex renewal: terms sent to Marcus.",
    warnings: [],
  },
};

it("says the cards' read failed and still draws the stop it holds", async () => {
  const engine = new FakeEngine();
  engine.cards.set(POST.id, structuredClone(POST));
  engine.handlers["execution.list"] = (_params, { refuse }) =>
    refuse({ code: -32603, message: "Temporary read failure." });
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const alert = await screen.findByRole("alert");
  await eventually(() => expect(alert).toHaveTextContent("Atlas couldn't read its cards."));
  const list = screen.getByRole("region", { name: "What needs you" });
  await eventually(() => expect(list).toHaveTextContent("Post in #deals"));
  expect(document.body.textContent).not.toContain("Nothing is stopping Atlas.");
});

it("says nothing failed once both reads arrive", async () => {
  const engine = new FakeEngine();
  engine.cards.set(POST.id, structuredClone(POST));
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const list = await screen.findByRole("region", { name: "What needs you" });
  await eventually(() => expect(list).toHaveTextContent("Post in #deals"));
  expect(document.body.textContent).not.toContain("Atlas couldn't read its cards.");
});

// R147 (N1, checkpoint 21): once the cards have been read, a failed refresh prints nothing at once;
// only after 5 s with no read succeeding does the title row say `This may be out of date.`, and the
// next read that succeeds clears it. The full `couldn't read` line is only for cards never read.
describe("a refresh that fails after the cards were read (R147)", () => {
  afterEach(() => vi.useRealTimers());

  async function readThenFail() {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const engine = new FakeEngine();
    engine.cards.set(POST.id, structuredClone(POST));
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const list = await screen.findByRole("region", { name: "What needs you" });
    await eventually(() => expect(list).toHaveTextContent("Post in #deals"));
    const good = engine.handlers["execution.list"];
    engine.handlers["execution.list"] = (_params, { refuse }) =>
      refuse({ code: -32603, message: "Temporary read failure." });
    return { engine, list, good };
  }

  const stale = () =>
    screen.queryByText("This may be out of date. Atlas will refresh it when it can.");

  it("prints nothing for one failed refresh, the stale line after 5 s, and clears it on a read", async () => {
    const { engine, list, good } = await readThenFail();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500);
    });
    expect(document.querySelector("[data-read-failed]")).toBeNull();
    expect(document.body.textContent).not.toContain("Atlas couldn't read its cards.");
    expect(stale()).toBeNull();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(4000);
    });
    const line = stale();
    expect(line).not.toBeNull();
    expect(line?.closest("[role=status]")).not.toBeNull();
    expect(document.querySelector("[data-read-failed]")).toBeNull();
    // The cards stay drawn under it, and no card moves for it: it is in the title row.
    expect(list).toHaveTextContent("Post in #deals");
    const titleRow = screen.getByRole("heading", { name: "Needs you", level: 1 }).parentElement
      ?.parentElement;
    expect(titleRow?.contains(line ?? null)).toBe(true);

    engine.handlers["execution.list"] = good;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1100);
    });
    expect(stale()).toBeNull();
  });

  it("read as none, then failing: the empty line stays and the stale line comes at 5 s", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    expect(await screen.findByText("Nothing is stopping Atlas.")).toBeInTheDocument();
    engine.handlers["execution.list"] = (_params, { refuse }) =>
      refuse({ code: -32603, message: "Temporary read failure." });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(6000);
    });
    expect(stale()).not.toBeNull();
    expect(screen.getByText("Nothing is stopping Atlas.")).toBeInTheDocument();
    expect(document.querySelector("[data-read-failed]")).toBeNull();
  });
});

// R180 (H1, the re-walk verdict): `Atlas couldn't read its cards.` is said only after a read has
// failed on an open connection. While the socket is still opening nothing has been read or refused:
// the page says nothing and draws no row until both reads are in.
describe("a socket slow to open (R180)", () => {
  afterEach(() => vi.useRealTimers());

  it("says nothing while the socket opens, and draws the cards once it is open", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const engine = new FakeEngine();
    engine.cards.set(POST.id, structuredClone(POST));
    const letOpen = engine.holdOpening();
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(6000);
    });
    expect(document.querySelector("[data-read-failed]")).toBeNull();
    expect(document.body.textContent).not.toContain("Atlas couldn't read its cards.");
    expect(document.body.textContent).not.toContain("Try again");
    expect(document.body.textContent).not.toContain("Nothing is stopping Atlas.");

    letOpen();
    const list = await screen.findByRole("region", { name: "What needs you" });
    await eventually(() => expect(list).toHaveTextContent("Post in #deals"));
    expect(document.body.textContent).not.toContain("Atlas couldn't read its cards.");
  });

  it("says the read failed once one is answered with an error on the open socket", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const engine = new FakeEngine();
    engine.cards.set(POST.id, structuredClone(POST));
    engine.handlers["execution.list"] = (_params, { refuse }) =>
      refuse({ code: -32603, message: "Temporary read failure." });
    const letOpen = engine.holdOpening();
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });
    expect(document.body.textContent).not.toContain("Atlas couldn't read its cards.");
    letOpen();
    const alert = await screen.findByRole("alert");
    await eventually(() => expect(alert).toHaveTextContent("Atlas couldn't read its cards."));
  });
});

// R2 (merge B1): main's cards page is followed (pages.changed): no read on a timer while it is.
// R147's lines hold there too, as one mechanism keyed to main's reach, with a retry and backoff.
describe("on a followed cards page, keyed to main's reach (R2)", () => {
  afterEach(() => vi.useRealTimers());
  const stale = () =>
    screen.queryByText("This may be out of date. Atlas will refresh it when it can.");

  async function followedThenFail() {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const engine = new FakeEngine();
    engine.pages.follows = ["cards"];
    engine.cards.set(POST.id, structuredClone(POST));
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const list = await screen.findByRole("region", { name: "What needs you" });
    await eventually(() => expect(list).toHaveTextContent("Post in #deals"));
    const good = engine.handlers["execution.list"];
    return { engine, list, good };
  }

  it("a failed read is tried again with backoff, the stale line comes at 5 s and a good try clears it", async () => {
    const { engine, list, good } = await followedThenFail();
    let reads = 0;
    engine.handlers["execution.list"] = (_params, { refuse }) => {
      reads += 1;
      refuse({ code: -32603, message: "Temporary read failure." });
    };
    // The engine names the page changed: one read, which fails. No timer reads it while followed,
    // so only the retry reads again.
    await act(async () => engine.pages.changed(["cards"]));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(6000);
    });
    expect(reads).toBeGreaterThan(1);
    expect(stale()).not.toBeNull();
    expect(document.querySelector("[data-read-failed]")).toBeNull();
    expect(list).toHaveTextContent("Post in #deals");

    engine.handlers["execution.list"] = good;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(31_000);
    });
    expect(stale()).toBeNull();
  });

  it("the approvals list's failed refresh is tried again, not left stale until the next connect (R176)", async () => {
    const { engine } = await followedThenFail();
    const good = engine.handlers["approval.list"];
    let reads = 0;
    engine.handlers["approval.list"] = (params, call) => {
      reads += 1;
      if (reads < 3) return call.refuse({ code: -32603, message: "Temporary read failure." });
      return good?.(params, call);
    };
    act(() => tellEach(engine.sockets, { type: "financial.changed", payload: { revision: 2 } }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(8000);
    });
    expect(reads).toBeGreaterThanOrEqual(3);
    expect(stale()).toBeNull();
  });

  it("out of reach, it keeps what it had, says it may be out of date at 5 s, and never that it couldn't read", async () => {
    const { engine, list } = await followedThenFail();
    engine.refusing = true;
    await act(async () => engine.drop());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });
    expect(stale()).toBeNull();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });
    expect(stale()).not.toBeNull();
    expect(list).toHaveTextContent("Post in #deals");
    expect(document.body.textContent).not.toContain("Atlas couldn't read its cards.");
  });
});
