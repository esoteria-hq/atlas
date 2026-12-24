// Tests for Atlas Code background PR & CI watcher store, transition detector, and UI controls.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { atom } from "nanostores";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  CodePrCheckRun,
  CodePrReviewThread,
  CodePrState,
  CodePrStatusResult,
} from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { BoxHandlesContext, createBoxHandles } from "../../src/renderer/app/session/box-handle";
import type { ChatStores } from "../../src/renderer/app/session/chat-context";
import { ChatContext } from "../../src/renderer/app/session/chat-context";
import { CodePrPanel } from "../../src/renderer/app/session/CodePrPanel";
import { CodePrTabLabel } from "../../src/renderer/app/session/CodeWorkspaceActions";
import { ToastHost } from "../../src/renderer/components/toast";
import type { Reply } from "../../src/renderer/store/chat";
import {
  DEFAULT_PR_WATCH_INTERVAL_MS,
  detectPrTransitions,
  getWatchedPrState,
  snapshotFromPrStatus,
  snapshotsEqual,
  startWatchingPr,
  stopAllPrWatches,
  stopWatchingPr,
} from "../../src/renderer/store/code-pr-watcher";
import type { EngineClient } from "../../src/shared/engine-client";

function makePrStatus(
  overrides: {
    number?: number;
    state?: CodePrState;
    checks?: CodePrCheckRun[];
    threads?: CodePrReviewThread[];
  } = {},
): CodePrStatusResult {
  return {
    status: "ok",
    branch: "feat/watcher",
    default_base_branch: "main",
    repo: "acme/atlas",
    pr: {
      number: overrides.number ?? 508,
      title: "Add background PR watcher",
      body: "Watches CI in the background.",
      state: overrides.state ?? "open",
      is_draft: false,
      url: `https://github.com/acme/atlas/pull/${overrides.number ?? 508}`,
      head_branch: "feat/watcher",
      base_branch: "main",
      mergeable: "MERGEABLE",
      review_decision: null,
    },
    checks: overrides.checks ?? [
      { name: "typecheck", state: "pass", conclusion: "SUCCESS" },
      { name: "pytest", state: "pending", conclusion: "PENDING" },
    ],
    threads: overrides.threads ?? [],
  };
}

function makeThread(id: string, resolved = false): CodePrReviewThread {
  return {
    id,
    path: "desktop/src/renderer/store/code-pr-watcher.ts",
    line: 12,
    original_line: 12,
    is_resolved: resolved,
    is_outdated: false,
    comments: [
      {
        id: `${id}-c1`,
        author: "reviewer",
        body: "Looks good, one small note.",
        created_at: "2026-12-24T06:00:00Z",
      },
    ],
  };
}

function makeFakeEngine(
  handler: (method: string, params: Record<string, unknown>) => Promise<unknown>,
) {
  const request = vi.fn(handler);
  const once = vi.fn(async () => ({ ok: true }));
  const engine = { request, once } as unknown as EngineClient;
  return { engine, request };
}

function makeChatStores(sessionId: string): ChatStores {
  const reply = { id: "r1", role: "atlas", parts: [] } as unknown as Reply;
  return {
    chat: {
      $chat: atom({
        sessionId,
        connection: "open",
        messages: [reply],
      }),
    },
  } as unknown as ChatStores;
}

const activeEngines: EngineClient[] = [];

function trackEngine(engine: EngineClient): EngineClient {
  activeEngines.push(engine);
  return engine;
}

afterEach(() => {
  for (const engine of activeEngines.splice(0)) {
    stopAllPrWatches(engine);
  }
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("detectPrTransitions", () => {
  it("detects CI pending -> pass and deduplicates identical snapshots", () => {
    const pending = snapshotFromPrStatus(makePrStatus());
    const allGreen = snapshotFromPrStatus(
      makePrStatus({
        checks: [
          { name: "typecheck", state: "pass", conclusion: "SUCCESS" },
          { name: "pytest", state: "pass", conclusion: "SUCCESS" },
        ],
      }),
    );

    expect(detectPrTransitions(pending, allGreen)).toEqual([
      { kind: "ci_passed", message: "PR #508: all 2 CI checks passed." },
    ]);
    expect(
      snapshotsEqual(
        allGreen,
        snapshotFromPrStatus(
          makePrStatus({
            checks: [
              { name: "typecheck", state: "pass", conclusion: "SUCCESS" },
              { name: "pytest", state: "pass", conclusion: "SUCCESS" },
            ],
          }),
        ),
      ),
    ).toBe(true);
    expect(detectPrTransitions(allGreen, allGreen)).toEqual([]);
  });

  it("detects new CI failures, truncates long lists, and ignores unchanged failures", () => {
    const pending = snapshotFromPrStatus(makePrStatus());
    const oneFail = snapshotFromPrStatus(
      makePrStatus({
        checks: [
          { name: "typecheck", state: "pass", conclusion: "SUCCESS" },
          { name: "pytest", state: "fail", conclusion: "FAILURE" },
        ],
      }),
    );

    expect(detectPrTransitions(pending, oneFail)).toEqual([
      { kind: "ci_failed", message: "PR #508: CI failed (pytest)." },
    ]);
    expect(detectPrTransitions(oneFail, oneFail)).toEqual([]);

    const manyFails = snapshotFromPrStatus(
      makePrStatus({
        checks: [
          { name: "pytest", state: "fail", conclusion: "FAILURE" },
          { name: "lint", state: "fail", conclusion: "FAILURE" },
          { name: "build", state: "fail", conclusion: "FAILURE" },
          { name: "e2e", state: "fail", conclusion: "FAILURE" },
          { name: "tokens", state: "fail", conclusion: "FAILURE" },
        ],
      }),
    );
    expect(detectPrTransitions(oneFail, manyFails)).toEqual([
      { kind: "ci_failed", message: "PR #508: CI failed (build, e2e, lint, +1 more)." },
    ]);
  });

  it("detects new unresolved review comments and PR merges, ignoring different PR numbers", () => {
    const base = snapshotFromPrStatus(makePrStatus({ threads: [makeThread("t1", false)] }));
    const twoNew = snapshotFromPrStatus(
      makePrStatus({
        threads: [makeThread("t1", false), makeThread("t2", false), makeThread("t3", false)],
      }),
    );
    expect(detectPrTransitions(base, twoNew)).toEqual([
      { kind: "review_comment", message: "PR #508: 2 new review comments." },
    ]);

    const oneNew = snapshotFromPrStatus(
      makePrStatus({
        threads: [makeThread("t1", false), makeThread("t2", false)],
      }),
    );
    expect(detectPrTransitions(base, oneNew)).toEqual([
      { kind: "review_comment", message: "PR #508: 1 new review comment." },
    ]);

    const merged = snapshotFromPrStatus(
      makePrStatus({ state: "merged", threads: [makeThread("t1", false)] }),
    );
    expect(detectPrTransitions(base, merged)).toEqual([
      { kind: "merged", message: "PR #508 merged." },
    ]);

    const otherPr = snapshotFromPrStatus(makePrStatus({ number: 999, state: "merged" }));
    expect(detectPrTransitions(base, otherPr)).toEqual([]);
  });
});

describe("code-pr-watcher polling lifecycle", () => {
  it("polls code_pr.status with include_logs: false, deduplicates polls, and auto-stops on merge", async () => {
    vi.useFakeTimers();
    const responses: CodePrStatusResult[] = [
      makePrStatus(),
      makePrStatus(),
      makePrStatus({
        checks: [
          { name: "typecheck", state: "pass", conclusion: "SUCCESS" },
          { name: "pytest", state: "pass", conclusion: "SUCCESS" },
        ],
      }),
      makePrStatus({
        checks: [
          { name: "typecheck", state: "pass", conclusion: "SUCCESS" },
          { name: "pytest", state: "pass", conclusion: "SUCCESS" },
        ],
        threads: [makeThread("t1", false)],
      }),
      makePrStatus({
        state: "merged",
        checks: [
          { name: "typecheck", state: "pass", conclusion: "SUCCESS" },
          { name: "pytest", state: "pass", conclusion: "SUCCESS" },
        ],
        threads: [makeThread("t1", false)],
      }),
    ];
    let index = 0;
    const { engine, request } = makeFakeEngine(
      async () => responses[Math.min(index++, responses.length - 1)],
    );
    trackEngine(engine);

    const messages: string[] = [];
    let tick = 1_000;
    startWatchingPr(engine, "s-watch", {
      notify: (msg) => messages.push(msg),
      now: () => (tick += 100),
    });

    await vi.advanceTimersByTimeAsync(0);
    expect(request).toHaveBeenCalledWith("code_pr.status", {
      session_id: "s-watch",
      include_logs: false,
    });
    expect(messages).toEqual([]);
    expect(getWatchedPrState(engine, "s-watch").watching).toBe(true);
    expect(getWatchedPrState(engine, "s-watch").lastCheckedAt).toBe(1_100);

    await vi.advanceTimersByTimeAsync(DEFAULT_PR_WATCH_INTERVAL_MS);
    expect(messages).toEqual([]);

    await vi.advanceTimersByTimeAsync(DEFAULT_PR_WATCH_INTERVAL_MS);
    expect(messages).toEqual(["PR #508: all 2 CI checks passed."]);

    await vi.advanceTimersByTimeAsync(DEFAULT_PR_WATCH_INTERVAL_MS);
    expect(messages).toEqual([
      "PR #508: all 2 CI checks passed.",
      "PR #508: 1 new review comment.",
    ]);

    await vi.advanceTimersByTimeAsync(DEFAULT_PR_WATCH_INTERVAL_MS);
    expect(messages).toEqual([
      "PR #508: all 2 CI checks passed.",
      "PR #508: 1 new review comment.",
      "PR #508 merged.",
    ]);
    expect(getWatchedPrState(engine, "s-watch").watching).toBe(false);

    const callCountAtMerge = request.mock.calls.length;
    await vi.advanceTimersByTimeAsync(DEFAULT_PR_WATCH_INTERVAL_MS * 3);
    expect(request.mock.calls.length).toBe(callCountAtMerge);
  });

  it("auto-stops cleanly on terminal status codes and isolates state per engine", async () => {
    vi.useFakeTimers();
    const terminalStatuses: CodePrStatusResult["status"][] = [
      "no_pr",
      "not_git_repo",
      "gh_missing",
      "gh_auth_required",
    ];

    for (const status of terminalStatuses) {
      const { engine, request } = makeFakeEngine(async () => ({
        status,
        branch: "main",
        default_base_branch: "main",
        repo: "acme/atlas",
        checks: [],
        threads: [],
      }));
      trackEngine(engine);

      startWatchingPr(engine, `s-${status}`, { intervalMs: 1_000, notify: vi.fn() });
      await vi.advanceTimersByTimeAsync(0);
      expect(getWatchedPrState(engine, `s-${status}`).watching).toBe(false);
      await vi.advanceTimersByTimeAsync(5_000);
      expect(request).toHaveBeenCalledTimes(1);
    }

    const engineA = trackEngine(makeFakeEngine(async () => makePrStatus()).engine);
    const engineB = trackEngine(makeFakeEngine(async () => makePrStatus()).engine);
    startWatchingPr(engineA, "shared-session", {
      intervalMs: 1_000,
      initialStatus: makePrStatus(),
      notify: vi.fn(),
    });
    expect(getWatchedPrState(engineA, "shared-session").watching).toBe(true);
    expect(getWatchedPrState(engineB, "shared-session").watching).toBe(false);

    stopAllPrWatches(engineA);
    expect(getWatchedPrState(engineA, "shared-session").watching).toBe(false);
  });

  it("recovers from transient poll errors and stops cleanly when stopWatchingPr is called", async () => {
    vi.useFakeTimers();
    let attemptCount = 0;
    const { engine, request } = makeFakeEngine(async () => {
      attemptCount += 1;
      if (attemptCount === 1) throw new Error("temporary network error");
      return makePrStatus({
        checks: [
          { name: "typecheck", state: "pass", conclusion: "SUCCESS" },
          { name: "pytest", state: "fail", conclusion: "FAILURE" },
        ],
      });
    });
    trackEngine(engine);
    const messages: string[] = [];

    startWatchingPr(engine, "s-retry", {
      intervalMs: 1_000,
      initialStatus: makePrStatus(),
      notify: (msg) => messages.push(msg),
    });

    await vi.advanceTimersByTimeAsync(1_000);
    expect(getWatchedPrState(engine, "s-retry").watching).toBe(true);
    expect(getWatchedPrState(engine, "s-retry").statusLine).toBe("Retrying on next check");
    expect(messages).toEqual([]);

    await vi.advanceTimersByTimeAsync(1_000);
    expect(messages).toEqual(["PR #508: CI failed (pytest)."]);

    stopWatchingPr(engine, "s-retry");
    expect(getWatchedPrState(engine, "s-retry").watching).toBe(false);
    await vi.advanceTimersByTimeAsync(5_000);
    expect(request).toHaveBeenCalledTimes(2);
  });

  it("ignores stale in-flight polls after stopWatchingPr and auto-stops when PR closes", async () => {
    vi.useFakeTimers();
    const pending: { resolve: ((value: CodePrStatusResult) => void) | null } = { resolve: null };
    const { engine } = makeFakeEngine(
      () =>
        new Promise<CodePrStatusResult>((resolve) => {
          pending.resolve = resolve;
        }),
    );
    trackEngine(engine);
    const messages: string[] = [];

    startWatchingPr(engine, "s-stale", {
      intervalMs: 1_000,
      initialStatus: makePrStatus(),
      notify: (msg) => messages.push(msg),
    });

    await vi.advanceTimersByTimeAsync(1_000);
    stopWatchingPr(engine, "s-stale");
    pending.resolve?.(
      makePrStatus({
        state: "merged",
      }),
    );
    await vi.advanceTimersByTimeAsync(0);
    expect(messages).toEqual([]);
    expect(getWatchedPrState(engine, "s-stale").watching).toBe(false);

    const closedEngine = trackEngine(
      makeFakeEngine(async () => makePrStatus({ state: "closed" })).engine,
    );
    startWatchingPr(closedEngine, "s-closed", {
      intervalMs: 1_000,
      initialStatus: makePrStatus(),
      notify: vi.fn(),
    });
    await vi.advanceTimersByTimeAsync(1_000);
    expect(getWatchedPrState(closedEngine, "s-closed").watching).toBe(false);
    expect(getWatchedPrState(closedEngine, "s-closed").statusLine).toBe("PR #508 closed");
  });

  it("keeps watching after CodePrPanel unmounts and delivers a ToastHost notification", async () => {
    vi.useFakeTimers();
    const initial = makePrStatus();
    const passed = makePrStatus({
      checks: [
        { name: "typecheck", state: "pass", conclusion: "SUCCESS" },
        { name: "pytest", state: "pass", conclusion: "SUCCESS" },
      ],
    });
    let current = initial;
    const { engine } = makeFakeEngine(async (method) => {
      if (method === "code_pr.status") return current;
      return {};
    });
    trackEngine(engine);

    const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const box = createBoxHandles();
    const stores = makeChatStores("s-unmount");

    const { rerender } = render(
      <QueryClientProvider client={queries}>
        <EngineContext value={engine}>
          <BoxHandlesContext value={box}>
            <ChatContext value={stores}>
              <CodePrPanel sessionId="s-unmount" />
              <ToastHost />
            </ChatContext>
          </BoxHandlesContext>
        </EngineContext>
      </QueryClientProvider>,
    );

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });

    const toggle = screen.getByRole("button", { name: "Watch CI" });
    fireEvent.click(toggle);
    expect(screen.getByRole("button", { name: "Watching CI" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    rerender(
      <QueryClientProvider client={queries}>
        <EngineContext value={engine}>
          <BoxHandlesContext value={box}>
            <ChatContext value={stores}>
              <ToastHost />
            </ChatContext>
          </BoxHandlesContext>
        </EngineContext>
      </QueryClientProvider>,
    );

    current = passed;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(DEFAULT_PR_WATCH_INTERVAL_MS);
    });

    expect(screen.getByRole("status")).toHaveTextContent("PR #508: all 2 CI checks passed.");
  });
});

describe("CodePrWatcherToggle and CodePrTabLabel UI", () => {
  it("toggles Watch CI on CodePrPanel and reflects watching state on CodePrTabLabel", async () => {
    const status = makePrStatus({
      checks: [
        { name: "typecheck", state: "pass", conclusion: "SUCCESS" },
        { name: "pytest", state: "fail", conclusion: "FAILURE" },
      ],
    });
    const { engine } = makeFakeEngine(async (method) => {
      if (method === "code_pr.status") return status;
      return {};
    });
    trackEngine(engine);

    const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const box = createBoxHandles();
    const stores = makeChatStores("s-ui");
    const user = userEvent.setup();

    render(
      <QueryClientProvider client={queries}>
        <EngineContext value={engine}>
          <BoxHandlesContext value={box}>
            <ChatContext value={stores}>
              <div role="tablist">
                <button type="button" role="tab" aria-selected="true">
                  <CodePrTabLabel sessionId="s-ui" enabled />
                </button>
              </div>
              <CodePrPanel sessionId="s-ui" />
            </ChatContext>
          </BoxHandlesContext>
        </EngineContext>
      </QueryClientProvider>,
    );

    const toggle = await screen.findByRole("button", { name: "Watch CI" });
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    const tab = screen.getByRole("tab", { name: /^PR/ });
    expect(tab).toHaveTextContent("#508");
    expect(tab.querySelector("[data-pr-watching]")).toBeNull();

    await user.click(toggle);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Watching CI" })).toHaveAttribute(
        "aria-pressed",
        "true",
      );
    });
    expect(tab.querySelector("[data-pr-watching]")).not.toBeNull();

    await user.click(screen.getByRole("button", { name: "Watching CI" }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Watch CI" })).toHaveAttribute(
        "aria-pressed",
        "false",
      );
    });
    expect(tab.querySelector("[data-pr-watching]")).toBeNull();
  });

  it("hides the Watch CI toggle on merged pull requests", async () => {
    const merged = makePrStatus({ state: "merged" });
    const { engine } = makeFakeEngine(async (method) => {
      if (method === "code_pr.status") return merged;
      return {};
    });
    trackEngine(engine);

    const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const box = createBoxHandles();
    const stores = makeChatStores("s-merged");

    render(
      <QueryClientProvider client={queries}>
        <EngineContext value={engine}>
          <BoxHandlesContext value={box}>
            <ChatContext value={stores}>
              <CodePrPanel sessionId="s-merged" />
            </ChatContext>
          </BoxHandlesContext>
        </EngineContext>
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Add background PR watcher")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Watch/ })).toBeNull();
  });
});
