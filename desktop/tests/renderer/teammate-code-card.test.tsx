// Teammate delegated Atlas Code cards: single card states (working/needs_you/done/failed/stopped),
// grouped multi-session card, in-chat turn placement, and TeammateDetailsView Coding sessions card.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { TeammateCodeSessionCard } from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import {
  placeTeammateCodeCards,
  TeammateCodeCards,
} from "../../src/renderer/app/cards/TeammateCodeCard";
import type { TranscriptMessage } from "../../src/renderer/store/chat";
import { createNavigator, NavigatorContext } from "../../src/renderer/store/nav";
import type { EngineClient } from "../../src/shared/engine-client";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

afterEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

function makeCard(overrides: Partial<TeammateCodeSessionCard> = {}): TeammateCodeSessionCard {
  return {
    code_session_id: "code-sess-1",
    teammate_id: "tm_builder",
    task_id: "task-code-1",
    title: "Fix retry backoff in worker",
    repo: "atlas",
    branch: "fix/retry-backoff",
    workspace_root: "/Users/dev/atlas",
    device_name: "MacBook Pro",
    approval_mode: "auto",
    state: "working",
    note: "",
    created_at: 1_750_000_010,
    updated_at: 1_750_000_020,
    finished_at: null,
    ...overrides,
  };
}

function renderCards(ui: ReactNode) {
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const navigator = createNavigator("home");
  const once = vi.fn().mockResolvedValue({ accepted: true, task: null });
  const client = { once } as unknown as EngineClient;
  const user = userEvent.setup();
  const view = render(
    <QueryClientProvider client={queries}>
      <EngineContext value={client}>
        <NavigatorContext value={navigator}>{ui}</NavigatorContext>
      </EngineContext>
    </QueryClientProvider>,
  );
  return { ...view, user, once, navigator };
}

function seedBuilderTeammate(engine: FakeEngine, cards: TeammateCodeSessionCard[]) {
  engine.teammates.teammates.push({
    id: "tm_builder",
    name: "Builder",
    label: "Engineering",
    description: "Ships code changes in Atlas Code.",
    avatar_color: "cobalt",
    avatar_shape: "circle",
    is_primary: false,
    hidden: false,
    pinned: false,
    session_id: "session-builder",
    model_override: null,
    effort_override: null,
    created_by_teammate_id: null,
    created_at: 0,
    updated_at: 0,
    memory_count: 0,
    routine_count: 0,
    working: false,
    waiting_count: 0,
    last_activity_at: null,
  });
  engine.teammates.codeSessions.set("tm_builder", cards);
  engine.seed(
    "session-builder",
    [
      ["rep", "Fix the retry backoff in the worker"],
      ["atlas", "I started an Atlas Code session on fix/retry-backoff."],
    ],
    "Builder",
  );
  const stored = engine.stored.get("session-builder");
  if (stored) stored.teammateId = "tm_builder";
  return stored;
}

describe("TeammateCodeCards", () => {
  it("renders a working single card with WorkingDots, meta, Open, and Stop sending task.stop", async () => {
    const card = makeCard({
      state: "working",
      task_id: "task-working-1",
      device_name: "Studio Mac",
      approval_mode: "ask",
    });
    const { user, once, navigator } = renderCards(<TeammateCodeCards cards={[card]} />);

    const cardEl = document.querySelector<HTMLElement>("[data-teammate-code-card]");
    expect(cardEl).not.toBeNull();
    expect(cardEl).toHaveAttribute("data-state", "working");
    expect(cardEl?.querySelector("[data-working-dots]")).not.toBeNull();
    expect(screen.getByText("Atlas Code")).toBeVisible();
    expect(screen.getByText("Working")).toBeVisible();
    expect(screen.getByText("Fix retry backoff in worker")).toBeVisible();
    expect(screen.getByText("atlas")).toBeVisible();
    expect(screen.getByText("fix/retry-backoff")).toBeVisible();
    expect(screen.getByText("Studio Mac")).toBeVisible();
    expect(screen.getByText("Ask")).toBeVisible();

    const stopBtn = screen.getByRole("button", { name: "Stop" });
    expect(stopBtn).toHaveAttribute("data-variant", "ghost");
    await user.click(stopBtn);
    await waitFor(() => {
      expect(once).toHaveBeenCalledWith("task.stop", { task_id: "task-working-1" });
    });

    const openBtn = screen.getByRole("button", { name: "Open" });
    expect(openBtn).toHaveAttribute("data-variant", "quiet");
    await user.click(openBtn);
    expect(navigator.$nav.get()).toMatchObject({ section: "session", id: "code-sess-1" });
  });

  it("renders needs_you with primary Review in Code, note box, and no Stop button", async () => {
    const card = makeCard({
      code_session_id: "code-sess-review",
      state: "needs_you",
      task_id: "task-wait-1",
      note: "Needs approval to run database migration",
    });
    const { user, navigator } = renderCards(<TeammateCodeCards cards={[card]} />);

    expect(screen.getByText("Needs you")).toBeVisible();
    expect(screen.getByText("Needs approval to run database migration")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();

    const reviewBtn = screen.getByRole("button", { name: "Review in Code" });
    expect(reviewBtn).toHaveAttribute("data-variant", "primary");
    await user.click(reviewBtn);
    expect(navigator.$nav.get()).toMatchObject({ section: "session", id: "code-sess-review" });
  });

  it("renders done, failed, and stopped states with matching pills and quiet Open", () => {
    const doneCard = makeCard({
      code_session_id: "code-done",
      state: "done",
      task_id: null,
      note: "All 14 tests pass.",
    });
    const { unmount } = renderCards(<TeammateCodeCards cards={[doneCard]} />);
    expect(screen.getByText("Done")).toBeVisible();
    expect(screen.getByText("All 14 tests pass.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
    expect(screen.getByRole("button", { name: "Open" })).toHaveAttribute("data-variant", "quiet");
    unmount();

    const failedCard = makeCard({
      code_session_id: "code-failed",
      state: "failed",
      task_id: null,
      note: "Exit code 1 in pytest tests/worker",
    });
    const second = renderCards(<TeammateCodeCards cards={[failedCard]} />);
    expect(screen.getByText("Failed")).toBeVisible();
    expect(screen.getByText("Exit code 1 in pytest tests/worker")).toBeVisible();
    expect(screen.getByRole("button", { name: "Open" })).toHaveAttribute("data-variant", "quiet");
    second.unmount();

    const stoppedCard = makeCard({
      code_session_id: "code-stopped",
      state: "stopped",
      task_id: null,
    });
    renderCards(<TeammateCodeCards cards={[stoppedCard]} />);
    expect(screen.getByText("Stopped")).toBeVisible();
    expect(screen.getByRole("button", { name: "Open" })).toHaveAttribute("data-variant", "quiet");
  });

  it("renders a grouped 3-session card with summary pill, compact rows, Stop, and Open/Review", async () => {
    const cards: TeammateCodeSessionCard[] = [
      makeCard({
        code_session_id: "code-1",
        task_id: "task-1",
        title: "Refactor auth middleware",
        repo: "atlas",
        branch: "feat/auth",
        state: "working",
        created_at: 100,
      }),
      makeCard({
        code_session_id: "code-2",
        task_id: "task-2",
        title: "Update billing webhook",
        repo: "atlas",
        branch: "feat/webhook",
        state: "working",
        created_at: 101,
      }),
      makeCard({
        code_session_id: "code-3",
        task_id: null,
        title: "Add rate limit metrics",
        repo: "site",
        branch: "feat/metrics",
        state: "done",
        created_at: 102,
      }),
    ];
    const { user, once, navigator } = renderCards(<TeammateCodeCards cards={cards} />);

    const groupEl = document.querySelector<HTMLElement>('[data-teammate-code-card="group"]');
    expect(groupEl).not.toBeNull();
    expect(screen.getByText("Atlas Code · 3 sessions")).toBeVisible();
    expect(screen.getByText("2 working")).toBeVisible();
    expect(groupEl?.querySelector("[data-working-dots]")).not.toBeNull();

    const row1 = document.querySelector<HTMLElement>('[data-teammate-code-row="code-1"]');
    const row2 = document.querySelector<HTMLElement>('[data-teammate-code-row="code-2"]');
    const row3 = document.querySelector<HTMLElement>('[data-teammate-code-row="code-3"]');
    expect(row1).not.toBeNull();
    expect(row2).not.toBeNull();
    expect(row3).not.toBeNull();

    await user.click(within(row1 as HTMLElement).getByRole("button", { name: "Stop" }));
    await waitFor(() => {
      expect(once).toHaveBeenCalledWith("task.stop", { task_id: "task-1" });
    });

    expect(within(row3 as HTMLElement).queryByRole("button", { name: "Stop" })).toBeNull();
    await user.click(within(row3 as HTMLElement).getByRole("button", { name: "Open" }));
    expect(navigator.$nav.get()).toMatchObject({ section: "session", id: "code-3" });
  });
});

describe("placeTeammateCodeCards", () => {
  const userMessage = (id: string, sec: number): TranscriptMessage => ({
    id,
    role: "rep",
    text: "Run code",
    messageId: 1,
    compacted: false,
    sentAt: sec * 1000,
    files: [],
  });
  const atlas = (id: string, sec: number): TranscriptMessage => ({
    id,
    role: "atlas",
    parts: [{ kind: "text", text: "Started" }],
    status: "complete",
    error: null,
    note: null,
    thought: null,
    thoughts: [],
    thoughtSeconds: null,
    thoughtStartedAt: null,
    sentAt: sec * 1000,
    changedAt: sec * 1000,
    rating: null,
    callIds: [],
    waiting: null,
    handoff: null,
  });

  it("matches cards to their turn's assistant reply and puts pre-reply launches in trailing", () => {
    const messages = [userMessage("r1", 100), atlas("a1", 105), userMessage("r2", 200)];
    const sessions = [
      makeCard({ code_session_id: "c1", created_at: 102 }),
      makeCard({ code_session_id: "c2", created_at: 103 }),
      makeCard({ code_session_id: "c3", created_at: 202 }),
    ];

    const placed = placeTeammateCodeCards(messages, sessions);
    expect(placed.byReplyId.get("a1")?.map((c) => c.code_session_id)).toEqual(["c1", "c2"]);
    expect(placed.trailing.map((c) => c.code_session_id)).toEqual(["c3"]);
  });
});

describe("Teammate chat and TeammateDetailsView integration", () => {
  it("shows the delegated card under the Teammate reply and opens the Code session on click", async () => {
    const engine = new FakeEngine();
    const nowSec = Math.floor(Date.now() / 1000);
    const card = makeCard({
      code_session_id: "code-delegated-1",
      task_id: "task-del-1",
      title: "Fix flaky pagination test",
      repo: "atlas",
      branch: "fix/pagination",
      state: "working",
      created_at: nowSec + 1,
      updated_at: nowSec + 2,
    });
    seedBuilderTeammate(engine, [card]);
    engine.seed("code-delegated-1", [["rep", "Fix flaky pagination test"]], "Fix pagination");
    engine.handlers["code_session.get"] = ({ session_id }, { answer }) =>
      answer({
        session:
          session_id === "code-delegated-1"
            ? {
                session_id: "code-delegated-1",
                workspace_root: "/Users/dev/atlas",
                repo: "atlas",
                branch: "fix/pagination",
                approval_mode: "auto",
              }
            : null,
      });

    const { user } = await openMainWindow({ engine });
    const rail = screen.getByRole("navigation", { name: "Atlas" });
    const team = await within(rail).findByRole("list", { name: "Team" });
    await user.click(within(team).getByRole("button", { name: "Builder" }));

    const cardEl = await waitFor(() => {
      const found = document.querySelector<HTMLElement>("[data-teammate-code-card]");
      expect(found).not.toBeNull();
      return found as HTMLElement;
    });
    expect(within(cardEl).getByText("Fix flaky pagination test")).toBeVisible();
    expect(within(cardEl).getByText("Working")).toBeVisible();

    await user.click(within(cardEl).getByRole("button", { name: "Open" }));
    await waitFor(() => {
      expect(screen.getByText("Fix flaky pagination test")).toBeVisible();
      expect(document.querySelector("[data-teammate-code-card]")).toBeNull();
    });
  });

  it("renders Coding sessions · N in TeammateDetailsView with Stop and Review/Open actions", async () => {
    const engine = new FakeEngine();
    const nowSec = Math.floor(Date.now() / 1000);
    seedBuilderTeammate(engine, [
      makeCard({
        code_session_id: "code-bento-1",
        task_id: "task-bento-1",
        title: "Migrate sqlite indexes",
        repo: "atlas",
        branch: "perf/indexes",
        state: "working",
        created_at: nowSec + 1,
      }),
      makeCard({
        code_session_id: "code-bento-2",
        task_id: null,
        title: "Approve schema drop",
        repo: "atlas",
        branch: "chore/drop-old",
        state: "needs_you",
        note: "Waiting on approval for destructive SQL",
        created_at: nowSec + 2,
      }),
    ]);
    engine.seed("code-bento-2", [["rep", "Approve schema drop"]], "Approve schema drop");
    engine.handlers["code_session.get"] = ({ session_id }, { answer }) =>
      answer({
        session:
          session_id === "code-bento-2"
            ? {
                session_id: "code-bento-2",
                workspace_root: "/Users/dev/atlas",
                repo: "atlas",
                branch: "chore/drop-old",
                approval_mode: "ask",
              }
            : null,
      });

    const { user } = await openMainWindow({ engine });
    const rail = screen.getByRole("navigation", { name: "Atlas" });
    const team = await within(rail).findByRole("list", { name: "Team" });
    await user.click(within(team).getByRole("button", { name: "Builder" }));
    await user.click(await screen.findByRole("button", { name: "About Builder" }));

    const dialog = await screen.findByRole("dialog", { name: "About Builder" });
    const codingCard = await waitFor(() => {
      const found = dialog.querySelector<HTMLElement>('[data-bento-card="coding-sessions"]');
      expect(found).not.toBeNull();
      return found as HTMLElement;
    });

    expect(within(codingCard).getByText("Coding sessions · 2")).toBeVisible();
    const row1 = codingCard.querySelector<HTMLElement>('[data-coding-session-row="code-bento-1"]');
    const row2 = codingCard.querySelector<HTMLElement>('[data-coding-session-row="code-bento-2"]');
    expect(row1).not.toBeNull();
    expect(row2).not.toBeNull();
    expect(row1?.querySelector("[data-working-dots]")).not.toBeNull();

    await user.click(within(row1 as HTMLElement).getByRole("button", { name: "Stop" }));
    await waitFor(() => {
      expect(engine.paramsSent("task.stop")).toEqual([
        expect.objectContaining({ task_id: "task-bento-1" }),
      ]);
    });

    const reviewBtn = within(row2 as HTMLElement).getByRole("button", { name: "Review" });
    expect(reviewBtn).toHaveAttribute("data-variant", "primary");
    await user.click(reviewBtn);

    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: "About Builder" })).toBeNull();
    });
  });

  it("never queries teammate.code_sessions on Normal Chats", async () => {
    const engine = new FakeEngine();
    engine.stored.createdWith("direct-chat-1", { chat_mode: "direct" });
    engine.seed(
      "direct-chat-1",
      [
        ["rep", "Hello"],
        ["atlas", "Hi there."],
      ],
      "Direct hello",
    );

    const { user } = await openMainWindow({ engine });
    const rail = screen.getByRole("navigation", { name: "Atlas" });
    const chats = await within(rail).findByRole("group", { name: "Chats" });
    await user.click(within(chats).getByRole("button", { name: "Direct hello" }));

    const log = await screen.findByRole("log", { name: "Messages" });
    expect(await within(log).findByText("Hi there.")).toBeVisible();
    expect(engine.paramsSent("teammate.code_sessions")).toEqual([]);
    expect(document.querySelector("[data-teammate-code-card]")).toBeNull();
  });
});
