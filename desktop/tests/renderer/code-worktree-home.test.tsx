// Unified 44px CodeWorktreeBar and Orca Worktree Code Home (Workspace Snapshot + 2x2 starter grid).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CodeSessionView, RpcMethod } from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { BoxHandlesContext, type BoxHandles } from "../../src/renderer/app/session/box-handle";
import { CodeWorktreeBar, repoShortName } from "../../src/renderer/app/session/CodeWorktreeBar";
import { NewChatInvite } from "../../src/renderer/app/session/new-chat-invite";
import { ApprovalsContext, createApprovals } from "../../src/renderer/store/approvals";
import { createNavigator, NavigatorContext } from "../../src/renderer/store/nav";
import { EngineClient } from "../../src/shared/engine-client";
import { DEV_SERVER, fakeBridge } from "./fake-bridge";
import { FakeComputer } from "./fake-grants";

const WORKTREE_SESSION: CodeSessionView = {
  session_id: "s-worktree",
  workspace_root: "/Users/dev/orca/workspaces/atlas/spurdog",
  approval_mode: "auto",
  branch: "feat/worktree",
  repo: "esoteria-hq/atlas",
};

interface MockOptions {
  files?: { path: string; status: string; added?: number; removed?: number }[];
  skills?: { name: string; description: string; category?: string }[];
  categories?: { name: string; count: number }[];
}

function startEngine(options: MockOptions = {}) {
  const files = options.files ?? [
    { path: "desktop/a.ts", status: "M", added: 8, removed: 2 },
    { path: "desktop/b.ts", status: "A", added: 3, removed: 1 },
  ];
  const skills = options.skills ?? [
    { name: "poteto-mode", description: "Engineering playbooks", category: "workflow" },
    { name: "verify-atlas", description: "Live app verification", category: "workflow" },
    { name: "atlas-brand", description: "Brand tokens", category: "design" },
  ];
  const categories = options.categories ?? [
    { name: "workflow", count: 2 },
    { name: "design", count: 1 },
  ];

  window.atlas = fakeBridge({
    computer: new FakeComputer(),
    server: DEV_SERVER,
    checked: () => "signed-in",
  });
  const client = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
  });
  vi.spyOn(client, "request").mockImplementation(((method: RpcMethod) => {
    if (method === "code_git.status") {
      return Promise.resolve({ root: WORKTREE_SESSION.workspace_root, files });
    }
    if (method === "code_git.worktrees") {
      return Promise.resolve({
        root: WORKTREE_SESSION.workspace_root,
        worktrees: [
          { path: WORKTREE_SESSION.workspace_root, branch: "feat/worktree" },
          { path: "/Users/dev/orca/workspaces/atlas/main", branch: "main" },
        ],
        branches: ["feat/worktree", "main"],
      });
    }
    if (method === "code_git.repos") {
      return Promise.resolve({
        repos: [{ name: "atlas", path: WORKTREE_SESSION.workspace_root, branch: "feat/worktree" }],
      });
    }
    if (method === "code_session.skills") {
      return Promise.resolve({ categories, skills });
    }
    return Promise.resolve({});
  }) as never);
  vi.spyOn(client, "once").mockImplementation(((
    _method: string,
    params: Record<string, unknown>,
  ) => {
    return Promise.resolve({ session: { ...WORKTREE_SESSION, ...params } });
  }) as never);

  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const nav = createNavigator("session");
  const approvals = createApprovals(client);
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queries}>
      <EngineContext value={client}>
        <ApprovalsContext value={approvals}>
          <NavigatorContext value={nav}>{children}</NavigatorContext>
        </ApprovalsContext>
      </EngineContext>
    </QueryClientProvider>
  );
  return { wrapper };
}

describe("CodeWorktreeBar", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("extracts canonical short repo name from owner/repo or falls back to folder basename", () => {
    expect(repoShortName(WORKTREE_SESSION)).toBe("atlas");
    expect(repoShortName({ ...WORKTREE_SESSION, repo: "" })).toBe("spurdog");
  });

  it("renders a single 44px bar with branch chip, Changes diff stats, Terminal, and Commit", async () => {
    const { wrapper } = startEngine();
    const onToggleChanges = vi.fn();
    const onToggleTerminal = vi.fn();
    const onCommit = vi.fn();
    const onDetachRepo = vi.fn();

    render(
      <CodeWorktreeBar
        codeSession={WORKTREE_SESSION}
        sessionId={WORKTREE_SESSION.session_id}
        title=""
        changesOpen={false}
        terminalOpen
        onToggleChanges={onToggleChanges}
        onToggleTerminal={onToggleTerminal}
        onCommit={onCommit}
        onDetachRepo={onDetachRepo}
      />,
      { wrapper },
    );

    const bar = document.querySelector<HTMLElement>("[data-code-worktree-bar]");
    expect(bar).not.toBeNull();
    expect(screen.getByRole("heading", { level: 1, name: "atlas" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Branch" })).toHaveTextContent("feat/worktree");
    expect(screen.getByText("Local")).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Changes/ })).toHaveTextContent("Changes (2)");
    });
    const changesBtn = screen.getByRole("button", { name: /Changes/ });
    expect(changesBtn).toHaveAttribute("aria-pressed", "false");
    expect(changesBtn).toHaveTextContent("+11");
    expect(changesBtn).toHaveTextContent("-3");

    const terminalBtn = screen.getByRole("button", { name: "Terminal" });
    expect(terminalBtn).toHaveAttribute("aria-pressed", "true");

    const commitBtn = screen.getByRole("button", { name: "Commit" });
    expect(commitBtn).toBeVisible();

    const user = userEvent.setup();
    await user.click(changesBtn);
    await user.click(terminalBtn);
    await user.click(commitBtn);

    expect(onToggleChanges).toHaveBeenCalledTimes(1);
    expect(onToggleTerminal).toHaveBeenCalledTimes(1);
    expect(onCommit).toHaveBeenCalledTimes(1);
  });

  it("hides Commit button and diff counts when the working tree is clean", async () => {
    const { wrapper } = startEngine({ files: [] });
    render(
      <CodeWorktreeBar
        codeSession={WORKTREE_SESSION}
        sessionId={WORKTREE_SESSION.session_id}
        title="Polish top bar"
        changesOpen
        terminalOpen={false}
        onToggleChanges={() => undefined}
        onToggleTerminal={() => undefined}
        onCommit={() => undefined}
        onDetachRepo={() => undefined}
      />,
      { wrapper },
    );

    expect(screen.getByRole("heading", { level: 1, name: "Polish top bar" })).toBeVisible();
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Changes" })).toHaveAttribute(
        "aria-pressed",
        "true",
      );
    });
    expect(screen.queryByRole("button", { name: "Commit" })).toBeNull();
  });
});

describe("CodeInvite (Orca Worktree Code Home)", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  function renderInvite(
    session: CodeSessionView,
    options: MockOptions = {},
    put = vi.fn(() => true),
  ) {
    const { wrapper } = startEngine(options);
    const box: BoxHandles = {
      attach: () => () => undefined,
      focus: () => undefined,
      put,
      stageMarkup: () => false,
    };
    render(
      <BoxHandlesContext value={box}>
        <NewChatInvite codeSession={session} />
      </BoxHandlesContext>,
      { wrapper },
    );
    return put;
  }

  it("renders repo/worktree heading, 4-cell Workspace Snapshot, and 2x2 starter cards", async () => {
    const put = renderInvite(WORKTREE_SESSION);

    const region = screen.getByRole("region", { name: "atlas / spurdog" });
    expect(region).toBeVisible();

    const snapshot = within(region).getByLabelText("Workspace snapshot");
    expect(snapshot).toHaveTextContent("Branch");
    expect(snapshot).toHaveTextContent("feat/worktree");
    expect(snapshot).toHaveTextContent("Mode");
    expect(snapshot).toHaveTextContent("Local · Auto");

    await waitFor(() => {
      expect(snapshot).toHaveTextContent("+11 -3 · 2 files");
      expect(snapshot).toHaveTextContent("3 (2 groups)");
    });

    const starters = within(region).getByRole("list", { name: "Start with" });
    const buttons = within(starters).getAllByRole("button");
    expect(buttons).toHaveLength(4);
    expect(buttons[0]).toHaveTextContent("Review uncommitted diff");
    expect(buttons[1]).toHaveTextContent("Run tests and checks");
    expect(buttons[2]).toHaveTextContent("Explain this architecture");
    expect(buttons[3]).toHaveTextContent("Plan a change");

    await userEvent.setup().click(buttons[0] as HTMLElement);
    expect(put).toHaveBeenCalledWith(
      "Review my current uncommitted git diff for bugs, edge cases, and polish.",
    );
  });

  it("shows Clean working tree and Connected Mac mode when remote", async () => {
    renderInvite(
      { ...WORKTREE_SESSION, device_id: "mac-1", approval_mode: "ask" },
      { files: [], skills: [], categories: [] },
    );

    const snapshot = screen.getByLabelText("Workspace snapshot");
    await waitFor(() => {
      expect(snapshot).toHaveTextContent("Clean");
      expect(snapshot).toHaveTextContent("0 (0 groups)");
    });
    expect(snapshot).toHaveTextContent("Connected Mac · Ask");
  });
});
