// Tests for the Atlas Code PR & CI panel (`CodePrPanel`), `PushAndPrBar` -> PR tab wiring,
// and the `/ship` built-in slash command in `CodeAutocompleteMenu`.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { atom } from "nanostores";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CodePrStatusResult, CodeSessionView, RpcMethod } from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { BoxHandlesContext, createBoxHandles } from "../../src/renderer/app/session/box-handle";
import type { ChatStores } from "../../src/renderer/app/session/chat-context";
import { ChatContext } from "../../src/renderer/app/session/chat-context";
import {
  activeCodeTrigger,
  applyCodeTrigger,
  SHIP_WORKFLOW_PROMPT,
} from "../../src/renderer/app/session/CodeAutocompleteMenu";
import { CodeWorkspacePane } from "../../src/renderer/app/session/CodeWorkspacePane";
import { Composer } from "../../src/renderer/app/session/Composer";
import type { Reply } from "../../src/renderer/store/chat";
import { IDLE } from "../../src/renderer/store/turns";
import { createUnsent } from "../../src/renderer/store/unsent";
import { EngineClient } from "../../src/shared/engine-client";
import { DEV_SERVER, fakeBridge } from "./fake-bridge";
import { FakeComputer } from "./fake-grants";

const OPEN_PR_STATUS: CodePrStatusResult = {
  status: "ok",
  branch: "feat/pr-panel",
  default_base_branch: "main",
  repo: "acme/atlas",
  pr: {
    number: 88,
    title: "Add PR & CI finish-line panel",
    body: "Ships the PR panel.",
    state: "open",
    is_draft: false,
    url: "https://github.com/acme/atlas/pull/88",
    head_branch: "feat/pr-panel",
    base_branch: "main",
    mergeable: "MERGEABLE",
    review_decision: "CHANGES_REQUESTED",
  },
  checks: [
    {
      name: "pytest",
      state: "FAILURE",
      conclusion: "FAILURE",
      bucket: "fail",
      workflow: "CI",
      details_url: "https://github.com/acme/atlas/actions/runs/1234/job/1",
      run_id: "1234",
      failed_log: "AssertionError: expected 200, got 500",
    },
    {
      name: "typecheck",
      state: "SUCCESS",
      conclusion: "SUCCESS",
      bucket: "pass",
      workflow: "CI",
      details_url: "https://github.com/acme/atlas/actions/runs/1234/job/2",
      run_id: "1234",
    },
    {
      name: "vercel/preview",
      state: "PENDING",
      bucket: "pending",
    },
  ],
  threads: [
    {
      id: "PRRT_kwDO123",
      path: "atlas/api/code_pr_ops.py",
      line: 42,
      original_line: 40,
      is_resolved: false,
      is_outdated: false,
      comments: [
        {
          id: "PRRC_1",
          author: "octocat",
          body: "Please bound the failed log excerpt length.",
          created_at: "2026-12-23T12:00:00Z",
          url: "https://github.com/acme/atlas/pull/88#discussion_r1",
        },
      ],
    },
  ],
};

afterEach(() => {
  vi.restoreAllMocks();
});

function renderPrWorkspace(
  prStatus: CodePrStatusResult,
  options: { initialTab?: "changes" | "pr" } = {},
) {
  const onceCalls: { method: string; params: Record<string, unknown> }[] = [];
  const request = async (method: string) => {
    if (method === "code_git.status") {
      return {
        root: "/work/atlas",
        branch: prStatus.branch ?? "feat/pr-panel",
        ahead: 1,
        behind: 0,
        files: [
          { path: "atlas/api/code_pr_ops.py", status: "M", unstaged: true, added: 5, removed: 0 },
        ],
      };
    }
    if (method === "code_git.diff") {
      return { root: "/work/atlas", diff: "+ok", added: 1, removed: 0 };
    }
    if (method === "code_session.checkpoints") {
      return { checkpoints: [] };
    }
    if (method === "code_git.worktrees") {
      return { root: "/work/atlas", worktrees: [], branches: ["main", "feat/pr-panel"] };
    }
    if (method === "code_pr.status") {
      return prStatus;
    }
    return {};
  };
  const once = async (method: string, params: Record<string, unknown>) => {
    onceCalls.push({ method, params });
    if (method === "code_pr.create") {
      return {
        ok: true,
        number: 99,
        url: "https://github.com/acme/atlas/pull/99",
        branch: "feat/pr-panel",
        summary: "Created pull request #99.",
      };
    }
    if (method === "code_pr.reply") {
      return {
        ok: true,
        thread_id: String(params.thread_id ?? ""),
        comment_id: "PRRC_2",
        is_resolved: Boolean(params.resolve),
        summary: params.resolve ? "Posted reply and resolved thread." : "Posted reply.",
      };
    }
    if (method === "code_pr.resolve_thread") {
      return {
        ok: true,
        thread_id: String(params.thread_id ?? ""),
        is_resolved: Boolean(params.resolved),
        summary: params.resolved ? "Resolved review thread." : "Reopened review thread.",
      };
    }
    if (method === "code_pr.merge") {
      return {
        ok: true,
        method: String(params.method ?? "squash"),
        summary: "Merged pull request #88.",
      };
    }
    return { ok: true };
  };

  const client = { request, once } as unknown as EngineClient;
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const reply = { id: "r1", role: "atlas", parts: [] } as unknown as Reply;
  const stores = {
    chat: {
      $chat: atom({
        sessionId: "code-pr-1",
        connection: "open",
        messages: [reply],
      }),
    },
  } as unknown as ChatStores;
  const box = createBoxHandles();
  const put = vi.fn(() => true);
  const focus = vi.fn();
  box.attach({ focus, put, stageMarkup: () => false });

  render(
    <QueryClientProvider client={queries}>
      <EngineContext value={client}>
        <BoxHandlesContext value={box}>
          <ChatContext value={stores}>
            <CodeWorkspacePane sessionId="code-pr-1" initialTab={options.initialTab ?? "pr"} />
          </ChatContext>
        </BoxHandlesContext>
      </EngineContext>
    </QueryClientProvider>,
  );

  return { onceCalls, put, focus, user: userEvent.setup() };
}

describe("CodePrPanel and PR workspace tab", () => {
  it("opens the PR tab from PushAndPrBar PR #N, shows checks/logs/threads, hands off to composer, replies, resolves, and merges", async () => {
    const { onceCalls, put, focus, user } = renderPrWorkspace(OPEN_PR_STATUS, {
      initialTab: "changes",
    });

    const prShortcut = await screen.findByRole("button", { name: "PR #88" });
    await user.click(prShortcut);

    expect(screen.getByRole("tab", { name: /^PR/ })).toHaveAttribute("aria-selected", "true");
    expect(await screen.findByText("Add PR & CI finish-line panel")).toBeInTheDocument();
    const summary = screen.getByRole("region", { name: "Pull request summary" });
    expect(within(summary).getByText("Open")).toBeInTheDocument();
    expect(within(summary).getByText("Changes requested")).toBeInTheDocument();
    expect(within(summary).getByRole("link", { name: "GitHub" })).toHaveAttribute(
      "href",
      "https://github.com/acme/atlas/pull/88",
    );

    const checksList = screen.getByRole("list", { name: "CI checks" });
    expect(within(checksList).getByText("pytest")).toBeInTheDocument();
    expect(within(checksList).getByText("typecheck")).toBeInTheDocument();
    expect(within(checksList).getByText("vercel/preview")).toBeInTheDocument();

    await user.click(within(checksList).getByRole("button", { name: "Show log" }));
    expect(screen.getByLabelText("Failed log for pytest")).toHaveTextContent(
      "AssertionError: expected 200, got 500",
    );

    await user.click(screen.getByRole("button", { name: "Fix failing CI" }));
    expect(put).toHaveBeenCalledWith(
      expect.stringContaining("AssertionError: expected 200, got 500"),
      "CI fix",
    );
    expect(focus).toHaveBeenCalled();

    const threadsList = screen.getByRole("list", { name: "Review threads" });
    expect(within(threadsList).getByText("atlas/api/code_pr_ops.py:42")).toBeInTheDocument();
    expect(within(threadsList).getByText("@octocat")).toBeInTheDocument();

    await user.click(within(threadsList).getByRole("button", { name: "Address in chat" }));
    expect(put).toHaveBeenCalledWith(
      expect.stringContaining("atlas/api/code_pr_ops.py:42"),
      "Review thread",
    );

    const replyBox = within(threadsList).getByRole("textbox", {
      name: "Reply to atlas/api/code_pr_ops.py:42",
    });
    await user.type(replyBox, "Capped at 4000 chars.");
    await user.click(within(threadsList).getByRole("button", { name: "Reply & resolve" }));
    await waitFor(() => {
      expect(onceCalls).toContainEqual({
        method: "code_pr.reply",
        params: {
          session_id: "code-pr-1",
          thread_id: "PRRT_kwDO123",
          body: "Capped at 4000 chars.",
          resolve: true,
        },
      });
    });

    await user.click(within(threadsList).getByRole("button", { name: "Resolve" }));
    await waitFor(() => {
      expect(onceCalls).toContainEqual({
        method: "code_pr.resolve_thread",
        params: {
          session_id: "code-pr-1",
          thread_id: "PRRT_kwDO123",
          resolved: true,
        },
      });
    });

    await user.click(screen.getByRole("button", { name: "Squash & merge" }));
    await user.click(screen.getByRole("button", { name: "Confirm squash & merge" }));
    await waitFor(() => {
      expect(onceCalls).toContainEqual({
        method: "code_pr.merge",
        params: {
          session_id: "code-pr-1",
          method: "squash",
        },
      });
    });
  });

  it("renders the PR creation form when no PR exists and submits code_pr.create", async () => {
    const { onceCalls, user } = renderPrWorkspace({
      status: "no_pr",
      branch: "feat/new-thing",
      default_base_branch: "main",
      checks: [],
      threads: [],
    });

    const titleBox = await screen.findByRole("textbox", { name: "PR title" });
    await user.type(titleBox, "Ship new thing");
    const bodyBox = screen.getByRole("textbox", { name: "PR body" });
    await user.type(bodyBox, "Tested locally.");
    await user.click(screen.getByRole("switch", { name: "Draft PR" }));
    await user.click(screen.getByRole("button", { name: "Create PR" }));

    await waitFor(() => {
      expect(onceCalls).toContainEqual({
        method: "code_pr.create",
        params: {
          session_id: "code-pr-1",
          title: "Ship new thing",
          body: "Tested locally.",
          base_branch: "main",
          draft: true,
        },
      });
    });
  });

  it("degrades calmly when GitHub CLI is missing", async () => {
    renderPrWorkspace({
      status: "gh_missing",
      branch: "feat/new-thing",
      detail: "Install GitHub CLI (`gh`) to view pull requests.",
      checks: [],
      threads: [],
    });

    expect(await screen.findByText("GitHub CLI isn't installed")).toBeInTheDocument();
    expect(screen.getByText(/Install GitHub CLI/)).toBeInTheDocument();
  });
});

describe("/ship built-in slash command", () => {
  it("expands /ship into the actionable ship workflow prompt via applyCodeTrigger", () => {
    const trigger = activeCodeTrigger("/sh", 3);
    expect(trigger).not.toBeNull();
    if (!trigger) throw new Error("expected trigger");
    const applied = applyCodeTrigger("/sh", trigger, "ship");
    expect(applied.text).toBe(SHIP_WORKFLOW_PROMPT);
    expect(applied.caret).toBe(SHIP_WORKFLOW_PROMPT.length);
  });

  it("suggests /ship in the Code composer autocomplete and inserts the expanded prompt", async () => {
    window.atlas = fakeBridge({
      computer: new FakeComputer(),
      server: DEV_SERVER,
      checked: () => "signed-in",
    });
    const client = new EngineClient({
      address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
    });
    vi.spyOn(client, "request").mockImplementation(((method: RpcMethod) => {
      if (method === "model_key.get") return Promise.resolve({ model: "claude-sonnet" });
      if (method === "code_git.status")
        return Promise.resolve({ root: "/work/atlas", branch: "main", files: [] });
      if (method === "code_git.worktrees")
        return Promise.resolve({ root: "/work/atlas", worktrees: [], branches: ["main"] });
      if (method === "code_session.skills") return Promise.resolve({ skills: [] });
      if (method === "skill.list") return Promise.resolve({ skills: [] });
      if (method === "connector.list") return Promise.resolve({ connectors: [] });
      return Promise.resolve({});
    }) as never);

    const session: CodeSessionView = {
      session_id: "s-ship",
      workspace_root: "/work/atlas",
      approval_mode: "ask",
      branch: "feat/ship",
      repo: "atlas",
    };
    const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queries}>
        <EngineContext value={client}>{children}</EngineContext>
      </QueryClientProvider>
    );

    render(
      <Composer
        sessionId="s-ship"
        opened={1}
        unsent={createUnsent()}
        started
        canSend
        turn={IDLE}
        onSend={() => true}
        onSendFiles={async () => ({ sessionId: "s-ship", files: [] })}
        onStop={() => {}}
        codeSession={session}
      />,
      { wrapper },
    );

    const user = userEvent.setup();
    const box = screen.getByRole("textbox", { name: "Message Atlas" });
    await user.type(box, "/sh");

    const list = await screen.findByRole("listbox", { name: "Skill suggestions" });
    const shipOption = within(list).getByRole("option", { name: /\/ship/ });
    expect(shipOption).toBeInTheDocument();

    await user.click(shipOption);
    expect(box).toHaveValue(SHIP_WORKFLOW_PROMPT);
  });
});
