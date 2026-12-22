// Atlas Code Daily-Driver Superpowers UI: inline post-edit diagnostics on CodeDiffCard,
// 1-click Undo turn + Push / Create PR in CodeWorkspacePane ChangesTab, and "Allow for session"
// on pending Atlas Code approval cards in CodeReplyView.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { atom } from "nanostores";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  ApprovalCard,
  CodeDiagnostic,
  CodeTurnCheckpointView,
  RpcMethod,
} from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { DecideContext } from "../../src/renderer/app/approvals";
import type { ChatStores } from "../../src/renderer/app/session/chat-context";
import { ChatContext } from "../../src/renderer/app/session/chat-context";
import { CodeReplyView } from "../../src/renderer/app/session/CodeReplyView";
import { CodeDiffCard } from "../../src/renderer/app/session/CodeStepCards";
import { CodeWorkspacePane } from "../../src/renderer/app/session/CodeWorkspacePane";
import { ApprovalsContext, createApprovals } from "../../src/renderer/store/approvals";
import {
  createChat,
  type CardPart,
  type Reply,
  type ReplyPart,
  type ToolStep,
} from "../../src/renderer/store/chat";
import { createMadeFiles } from "../../src/renderer/store/made-files";
import { createNavigator, NavigatorContext } from "../../src/renderer/store/nav";
import { createSessionList } from "../../src/renderer/store/sessions";
import { createSidePane, SidePaneContext } from "../../src/renderer/store/side-pane";
import { createUnsent } from "../../src/renderer/store/unsent";
import { EngineClient } from "../../src/shared/engine-client";
import { DEV_SERVER, fakeBridge } from "./fake-bridge";
import { FakeComputer } from "./fake-grants";

function initBridge() {
  window.atlas = fakeBridge({
    computer: new FakeComputer(),
    server: DEV_SERVER,
    checked: () => "signed-in",
  });
}

function makeEditStep(diagnostics?: CodeDiagnostic[]): ToolStep {
  return {
    kind: "tool",
    callId: "call-edit-1",
    name: "CodeEdit",
    arguments: { path: "src/app.ts" },
    doing: "Editing src/app.ts",
    did: "Edited src/app.ts",
    state: "done",
    summary: "Updated src/app.ts",
    waiting: null,
    at: null,
    infoCards: [],
    detail: {
      kind: "edit",
      path: "src/app.ts",
      diff: "@@ -1 +1 @@\n-const x = 1;\n+const x: number = 'oops';",
      added: 1,
      removed: 1,
      ...(diagnostics !== undefined ? { diagnostics } : {}),
    },
  };
}

function makeCodeApprovalCard(overrides: Partial<ApprovalCard> = {}): ApprovalCard {
  return {
    id: "card-code-1",
    session_id: "s-code",
    place: "chat",
    kind: "tool.action",
    account: "the user's computer",
    summary: "Edit src/app.ts",
    status: "pending",
    lifecycle: { status: "pending" },
    edited: false,
    body: {
      kind: "tool.action",
      tool_action: {
        app: "Atlas Code",
        lines: [{ label: "File", value: "src/app.ts" }],
      },
    },
    category: "answer",
    proposed_at: 1_700_000_000,
    click_only: false,
    yes_word: "Edit",
    state_revision: 2,
    ...overrides,
  };
}

function makeReply(parts: ReplyPart[]): Reply {
  return {
    id: "m-code-1",
    role: "atlas",
    parts,
    status: "complete",
    error: null,
    note: null,
    thought: null,
    thoughts: [],
    thoughtSeconds: null,
    thoughtStartedAt: null,
    handoff: null,
    sentAt: Date.now(),
    changedAt: Date.now(),
    rating: null,
    callIds: [],
    waiting: null,
  };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("CodeStepCards inline post-edit diagnostics", () => {
  it("renders diagnostics badge and lines for CodeEdit and hides them when empty", () => {
    const stepWithDiags = makeEditStep([
      {
        file: "src/app.ts",
        line: 12,
        severity: "error",
        message: "Type 'string' is not assignable to type 'number'.",
        source: "tsc",
      },
      {
        file: "src/app.ts",
        line: 18,
        severity: "warning",
        message: "Unused variable 'tmp'.",
        source: "biome",
      },
    ]);

    const { rerender } = render(<CodeDiffCard step={stepWithDiags} />);

    const badge = document.querySelector<HTMLElement>("[data-code-diagnostics-badge]");
    expect(badge).not.toBeNull();
    expect(badge).toHaveTextContent("1 error · 1 warning");

    const list = screen.getByRole("list", { name: "Diagnostics" });
    expect(within(list).getByText("src/app.ts:12")).toBeInTheDocument();
    expect(
      within(list).getByText(/Type 'string' is not assignable to type 'number'\./),
    ).toBeInTheDocument();
    expect(within(list).getByText("(tsc)")).toBeInTheDocument();
    expect(within(list).getByText("src/app.ts:18")).toBeInTheDocument();
    expect(within(list).getByText("(biome)")).toBeInTheDocument();

    rerender(<CodeDiffCard step={makeEditStep([])} />);
    expect(document.querySelector("[data-code-diagnostics-badge]")).toBeNull();
    expect(screen.queryByRole("list", { name: "Diagnostics" })).toBeNull();
  });
});

describe("CodeWorkspacePane ChangesTab superpowers", () => {
  function renderWorkspacePane(checkpoints: CodeTurnCheckpointView[]) {
    initBridge();
    const client = new EngineClient({
      address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
    });
    const onceCalls: { method: string; params: Record<string, unknown> }[] = [];

    vi.spyOn(client, "request").mockImplementation(((method: RpcMethod) => {
      if (method === "code_git.status") {
        return Promise.resolve({
          root: "/work/atlas",
          branch: "feat/superpowers",
          ahead: 1,
          behind: 0,
          files: [{ path: "src/app.ts", status: "M", unstaged: true, added: 3, removed: 1 }],
        });
      }
      if (method === "code_git.diff") {
        return Promise.resolve({ root: "/work/atlas", diff: "+hello", added: 1, removed: 0 });
      }
      if (method === "code_session.checkpoints") {
        return Promise.resolve({ checkpoints });
      }
      return Promise.resolve({});
    }) as never);

    vi.spyOn(client, "once").mockImplementation(((
      method: string,
      params: Record<string, unknown>,
    ) => {
      onceCalls.push({ method, params });
      if (method === "code_session.restore_checkpoint") {
        return Promise.resolve({
          restored: true,
          checkpoint_id: String(params.checkpoint_id ?? ""),
          tree_sha: "abc123",
          summary: "Restored workspace to turn 2.",
        });
      }
      if (method === "code_git.action") {
        if (params.action === "push") {
          return Promise.resolve({
            ok: true,
            action: "push",
            summary: "Pushed feat/superpowers to origin.",
          });
        }
        if (params.action === "create_pr") {
          return Promise.resolve({
            ok: true,
            action: "create_pr",
            summary: "Created pull request #42.",
            pr_url: "https://github.com/esoteria-hq/atlas/pull/42",
          });
        }
      }
      return Promise.resolve({ ok: true, action: "stage", summary: "Done." });
    }) as never);

    const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const chatStores = {
      chat: {
        $chat: atom({
          sessionId: "s-code",
          messages: [],
          turn: { kind: "idle" },
          loading: false,
          error: null,
          older: null,
        }),
      },
      sessions: createSessionList(client, { queries }),
      unsent: createUnsent(),
      madeFiles: createMadeFiles(),
    } as unknown as ChatStores;

    render(
      <QueryClientProvider client={queries}>
        <EngineContext value={client}>
          <ChatContext value={chatStores}>
            <CodeWorkspacePane sessionId="s-code" initialTab="changes" />
          </ChatContext>
        </EngineContext>
      </QueryClientProvider>,
    );

    return { onceCalls };
  }

  it("shows Undo turn when checkpoints exist and triggers code_session.restore_checkpoint", async () => {
    const { onceCalls } = renderWorkspacePane([
      {
        checkpoint_id: "cp-2",
        session_id: "s-code",
        turn_index: 2,
        tree_sha: "sha2",
        label: "Refactor parser",
        created_at: 1_700_000_200,
      },
      {
        checkpoint_id: "cp-1",
        session_id: "s-code",
        turn_index: 1,
        tree_sha: "sha1",
        label: "Initial edit",
        created_at: 1_700_000_100,
      },
    ]);

    const user = userEvent.setup();
    const undoBtn = await screen.findByRole("button", { name: "Undo turn" });
    const picker = screen.getByRole("combobox", { name: "Turn checkpoint" });
    await user.selectOptions(picker, "cp-1");
    await user.click(undoBtn);

    await waitFor(() => {
      expect(onceCalls).toContainEqual({
        method: "code_session.restore_checkpoint",
        params: { session_id: "s-code", checkpoint_id: "cp-1" },
      });
    });
  });

  it("hides Undo turn when there are no checkpoints and runs Push and Create PR actions", async () => {
    const { onceCalls } = renderWorkspacePane([]);
    const user = userEvent.setup();

    await screen.findByText("Changes · 1");
    expect(screen.queryByRole("button", { name: "Undo turn" })).toBeNull();

    await user.click(screen.getByRole("button", { name: "Push" }));
    await waitFor(() => {
      expect(onceCalls).toContainEqual({
        method: "code_git.action",
        params: { session_id: "s-code", action: "push" },
      });
    });

    await user.click(screen.getByRole("button", { name: "Create PR" }));
    const titleInput = screen.getByRole("textbox", { name: "Pull request title" });
    await user.type(titleInput, "Add Atlas Code daily-driver superpowers");
    await user.click(screen.getByRole("button", { name: "Submit PR" }));

    await waitFor(() => {
      expect(onceCalls).toContainEqual({
        method: "code_git.action",
        params: {
          session_id: "s-code",
          action: "create_pr",
          title: "Add Atlas Code daily-driver superpowers",
        },
      });
    });
    expect(
      await screen.findByRole("link", { name: "https://github.com/esoteria-hq/atlas/pull/42" }),
    ).toBeInTheDocument();
  });
});

describe("CodeReplyView Allow for session on approval cards", () => {
  function renderCodeReply(card: ApprovalCard) {
    initBridge();
    const client = new EngineClient({
      address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
    });
    const grants: Record<string, unknown>[] = [];
    const decide = vi.fn();

    vi.spyOn(client, "once").mockImplementation(((
      method: string,
      params: Record<string, unknown>,
    ) => {
      if (method === "code_session.grant") {
        grants.push(params);
        return Promise.resolve({
          granted: true,
          session_id: params.session_id,
          scope: params.scope,
          pattern: params.pattern,
        });
      }
      return Promise.resolve({});
    }) as never);

    const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const stores: ChatStores = {
      chat: createChat(client),
      sessions: createSessionList(client, { queries }),
      unsent: createUnsent(),
      madeFiles: createMadeFiles(),
    };
    const approvals = createApprovals(client);
    const part: CardPart = { kind: "approval", card, deciding: false, problem: null };

    render(
      <QueryClientProvider client={queries}>
        <EngineContext value={client}>
          <ApprovalsContext value={approvals}>
            <NavigatorContext value={createNavigator("home")}>
              <SidePaneContext value={createSidePane()}>
                <ChatContext value={stores}>
                  <DecideContext value={decide}>
                    <CodeReplyView reply={makeReply([part])} newest rating={null} askAgain={null} />
                  </DecideContext>
                </ChatContext>
              </SidePaneContext>
            </NavigatorContext>
          </ApprovalsContext>
        </EngineContext>
      </QueryClientProvider>,
    );

    return { grants, decide };
  }

  it("renders Allow for session on pending CodeEdit card, grants tool scope, and approves", async () => {
    const { grants, decide } = renderCodeReply(makeCodeApprovalCard());
    const user = userEvent.setup();

    await user.click(screen.getByRole("button", { name: "Allow for session" }));

    await waitFor(() => {
      expect(grants).toEqual([{ session_id: "s-code", scope: "tool", pattern: "CodeEdit" }]);
    });
    expect(decide).toHaveBeenCalledWith("card-code-1", "approve", "pressed", undefined, 2);
  });

  it("grants shell_prefix with the leading executable token for pending CodeShell cards", async () => {
    const shellCard = makeCodeApprovalCard({
      id: "card-shell-1",
      summary: "Run a command in your workspace",
      yes_word: "Run",
      body: {
        kind: "tool.action",
        tool_action: {
          app: "Atlas Code",
          lines: [{ label: "Command", value: "CI=1 pytest tests/test_superpowers.py" }],
        },
      },
    });
    const { grants, decide } = renderCodeReply(shellCard);
    const user = userEvent.setup();

    await user.click(screen.getByRole("button", { name: "Allow for session" }));

    await waitFor(() => {
      expect(grants).toEqual([{ session_id: "s-code", scope: "shell_prefix", pattern: "pytest" }]);
    });
    expect(decide).toHaveBeenCalledWith("card-shell-1", "approve", "pressed", undefined, 2);
  });

  it("does not render Allow for session on non-pending approval cards", () => {
    renderCodeReply(
      makeCodeApprovalCard({
        status: "sent",
        lifecycle: { status: "sent", decided_at: 1_700_000_050 },
      }),
    );

    expect(screen.queryByRole("button", { name: "Allow for session" })).toBeNull();
  });
});
