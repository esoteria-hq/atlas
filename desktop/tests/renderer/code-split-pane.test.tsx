// Calm 2-pane split view for parallel Atlas Code threads: live streaming in both panes,
// independent composer sends and approval decisions, Swap / Focus / Close controls, and clean
// single-pane convergence when primary navigates onto the split thread.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { ApprovalCard, CodeSessionBadge, CodeSessionView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage } from "./open-session";

const ATLAS = "/Users/dev/src/atlas";
const WORKTREE = "/Users/dev/src/.atlas-worktrees/atlas-split";

function makeCard(id: string, status: "pending" | "sent" | "dismissed"): ApprovalCard {
  return {
    id,
    kind: "tool.action",
    place: "chat",
    account: "",
    session_id: "code-right",
    summary: "Run bun test",
    status,
    lifecycle:
      status === "pending"
        ? { status: "pending" }
        : status === "sent"
          ? { status: "sent" }
          : { status: "dismissed" },
    edited: false,
    category: "answer",
    proposed_at: 1_700_000_000,
    click_only: false,
    yes_word: "Run",
    state_revision: 1,
    body: {
      kind: "tool.action",
      tool_action: { app: "Atlas Code", lines: [{ label: "Command", value: "bun test" }] },
    },
  };
}

function splitEngine() {
  const engine = new FakeEngine();
  const decided: { card_id: string; decision: string }[] = [];
  const badges: Record<string, CodeSessionBadge> = {
    "code-left": { workspace: ATLAS, branch: "main" },
    "code-right": { workspace: WORKTREE, branch: "atlas/split-rt" },
  };
  const views: Record<string, CodeSessionView> = {
    "code-left": {
      session_id: "code-left",
      workspace_root: ATLAS,
      repo: "esoteria-hq/atlas",
      branch: "main",
      approval_mode: "ask",
      harness: "atlas",
      title: "Atlas thread",
    },
    "code-right": {
      session_id: "code-right",
      workspace_root: WORKTREE,
      repo: "esoteria-hq/atlas",
      branch: "atlas/split-rt",
      approval_mode: "ask",
      harness: "claude_code",
      title: "Claude thread",
    },
  };
  engine.handlers["session.list"] = (_params, { answer }) =>
    answer({
      sessions: engine.stored
        .listed()
        .map((entry) => ({ ...entry, code: badges[entry.id] ?? null })),
    });
  engine.handlers["code_session.list"] = (_params, { answer }) =>
    answer({ sessions: Object.values(views) });
  engine.handlers["code_session.get"] = (params, { answer }) =>
    answer({ session: views[params.session_id] ?? null });
  engine.handlers["approval.decide"] = (params, { answer }) => {
    decided.push({ card_id: params.approval_id, decision: params.decision });
    answer({
      card: makeCard(params.approval_id, params.decision === "approve" ? "sent" : "dismissed"),
    });
  };
  engine.seed(
    "code-left",
    [
      ["rep", "Check left pane"],
      ["atlas", "Left pane ready."],
    ],
    "Atlas thread",
  );
  engine.seed(
    "code-right",
    [
      ["rep", "Check right pane"],
      ["atlas", "Right pane ready."],
    ],
    "Claude thread",
  );
  return { engine, decided };
}

async function openLeftInCodeMode(engine: FakeEngine) {
  const ctx = await openSessionPage(engine);
  const rail = screen.getByRole("navigation", { name: "Atlas" });
  await ctx.user.click(within(rail).getByRole("button", { name: "Code" }));
  await ctx.user.click(await screen.findByRole("button", { name: "Atlas thread" }));
  const log = await screen.findByRole("log", { name: "Messages" });
  await within(log).findByText("Left pane ready.");
  return ctx;
}

describe("CodeSplitPane", () => {
  afterEach(() => {
    localStorage.clear();
    sessionStorage.clear();
  });

  it("renders two Code threads side-by-side with live streaming, composer send, and approval decisions", async () => {
    const { engine, decided } = splitEngine();
    const { user } = await openLeftInCodeMode(engine);

    await user.click(await screen.findByRole("button", { name: "Open Claude thread in split" }));

    const splitPane = await screen.findByRole("region", { name: "Split thread: Claude thread" });
    const splitHeader = splitPane.querySelector<HTMLElement>("[data-code-split-header]");
    expect(splitHeader).not.toBeNull();
    expect(within(splitPane).getByText("Right pane ready.")).toBeInTheDocument();
    expect(within(splitHeader as HTMLElement).getByText("atlas/split-rt")).toBeInTheDocument();
    expect(within(splitHeader as HTMLElement).getByText("Claude Code")).toBeInTheDocument();

    // Send a message from the split pane's own composer and stream a live reply + approval card.
    const splitComposer = within(splitPane).getByRole("textbox", { name: "Message Atlas" });
    await user.type(splitComposer, "Run tests in worktree{Enter}");
    const run = await engine.nextRun();
    expect(run.sessionId).toBe("code-right");
    expect(run.prompt).toBe("Run tests in worktree");

    const card = makeCard("card-split-1", "pending");
    await engineDoes(() => {
      run.delta("Streaming live in split pane.");
      engine.publish("code-right", "approval.request", { card });
    });

    expect(within(splitPane).getByText("Streaming live in split pane.")).toBeInTheDocument();
    const [primaryLog] = screen.getAllByRole("log", { name: "Messages" });
    expect(primaryLog && within(primaryLog).getByText("Left pane ready.")).toBeTruthy();

    await user.click(within(splitPane).getByRole("button", { name: "Run" }));
    await waitFor(() =>
      expect(decided).toEqual([{ card_id: "card-split-1", decision: "approve" }]),
    );
  });

  it("supports Swap, Focus, and Close split controls cleanly", async () => {
    const { engine } = splitEngine();
    const { user } = await openLeftInCodeMode(engine);

    await user.click(await screen.findByRole("button", { name: "Open Claude thread in split" }));
    const splitPane = await screen.findByRole("region", { name: "Split thread: Claude thread" });

    // Swap puts Claude thread in the primary pane and Atlas thread in the split pane.
    await user.click(within(splitPane).getByRole("button", { name: "Swap split panes" }));
    const swappedPane = await screen.findByRole("region", { name: "Split thread: Atlas thread" });
    expect(within(swappedPane).getByText("Left pane ready.")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "Claude thread" })).toBeInTheDocument(),
    );

    // Focus promotes Atlas thread to sole primary and closes split view.
    await user.click(within(swappedPane).getByRole("button", { name: "Focus split thread" }));
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: /^Split thread:/ })).toBeNull(),
    );
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "Atlas thread" })).toBeInTheDocument(),
    );

    // Re-open split and Close split stays on primary thread.
    await user.click(await screen.findByRole("button", { name: "Open Claude thread in split" }));
    const reopened = await screen.findByRole("region", { name: "Split thread: Claude thread" });
    await user.click(within(reopened).getByRole("button", { name: "Close split view" }));
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: /^Split thread:/ })).toBeNull(),
    );
    expect(screen.getByRole("heading", { name: "Atlas thread" })).toBeInTheDocument();
  });

  it("closes split automatically when navigating primary onto the split thread", async () => {
    const { engine } = splitEngine();
    const { user } = await openLeftInCodeMode(engine);

    await user.click(await screen.findByRole("button", { name: "Open Claude thread in split" }));
    await screen.findByRole("region", { name: "Split thread: Claude thread" });

    const rail = screen.getByRole("navigation", { name: "Atlas" });
    await user.click(within(rail).getByRole("button", { name: "Claude thread" }));
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: /^Split thread:/ })).toBeNull(),
    );
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "Claude thread" })).toBeInTheDocument(),
    );
  });
});
