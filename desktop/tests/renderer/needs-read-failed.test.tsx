// When the cards' read has failed, Needs you says so and draws what it still holds.
import { act, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { eventually } from "./eventually";
import { FakeEngine } from "./fake-engine";
import { tellEach } from "./fake-socket";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { openMainWindow, railTo } from "./open-main-window";

const ACCOUNT = "dana@northwind.io";

const POST: ApprovalCard = {
  ...structuredClone(PRICING_DRAFT),
  id: "card-post",
  kind: "slack.send",
  account: ACCOUNT,
  place: "approvals",
  summary: "Slack to #deals: Globex renewal note",
  heading: "Post in #deals",
  status: "failed",
  lifecycle: { status: "failed", stuck: true, problem: "Slack isn't connected any more." },
  body: {
    kind: "slack.send",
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

describe("a refresh that fails after the cards were read", () => {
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

describe("a socket slow to open", () => {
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

describe("on a followed cards page, keyed to main's reach", () => {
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

  it("the approvals list's failed refresh is tried again, not left stale until the next connect", async () => {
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

describe("Try again retries approval.list as well as execution.list", () => {
  it("on Needs you, Try again immediately retries approval.list when approval.list failed first", async () => {
    const engine = new FakeEngine();
    engine.cards.set(POST.id, structuredClone(POST));
    const good = engine.handlers["approval.list"];
    let fail = true;
    let reads = 0;
    engine.handlers["approval.list"] = (params, call) => {
      if (params.include_recent) reads += 1;
      return fail
        ? call.refuse({ code: -32603, message: "Temporary read failure." })
        : good?.(params, call);
    };
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const alert = await screen.findByRole("alert");
    await eventually(() => expect(alert).toHaveTextContent("Atlas couldn't read its cards."));

    fail = false;
    const before = reads;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(reads).toBe(before + 1);
    const list = screen.getByRole("region", { name: "What needs you" });
    await eventually(() => expect(list).toHaveTextContent("Post in #deals"));
    expect(document.querySelector("[data-read-failed]")).toBeNull();
  });

  it("on Work, Try again immediately retries approval.list when approval.list failed first", async () => {
    const engine = new FakeEngine();
    engine.cards.set(POST.id, structuredClone(POST));
    const good = engine.handlers["approval.list"];
    let fail = true;
    let reads = 0;
    engine.handlers["approval.list"] = (params, call) => {
      if (params.include_recent) reads += 1;
      return fail
        ? call.refuse({ code: -32603, message: "Temporary read failure." })
        : good?.(params, call);
    };
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Work");
    await screen.findByText(/Atlas couldn't read its work/);

    fail = false;
    const before = reads;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(reads).toBe(before + 1);
    await eventually(() => expect(screen.queryByText(/Atlas couldn't read its work/)).toBeNull());
  });

  it("on Sales, Try again immediately retries approval.list when approval.list failed first", async () => {
    const engine = new FakeEngine();
    engine.cards.set(POST.id, structuredClone(POST));
    const good = engine.handlers["approval.list"];
    let fail = true;
    let reads = 0;
    engine.handlers["approval.list"] = (params, call) => {
      if (params.include_recent) reads += 1;
      return fail
        ? call.refuse({ code: -32603, message: "Temporary read failure." })
        : good?.(params, call);
    };
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Sales");
    await screen.findByText("Atlas couldn't read its sales work. Nothing was changed.");

    fail = false;
    const before = reads;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(reads).toBe(before + 1);
    await eventually(() =>
      expect(
        screen.queryByText("Atlas couldn't read its sales work. Nothing was changed."),
      ).toBeNull(),
    );
  });
});
