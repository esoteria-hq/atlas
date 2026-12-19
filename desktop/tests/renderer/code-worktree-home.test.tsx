// Whisper-quiet 44px CodeWorktreeBar and serene Code Home (repo heading only, zero starter cards).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CodeSessionView, RpcMethod } from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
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
}

function startEngine(options: MockOptions = {}) {
  const files = options.files ?? [
    { path: "desktop/a.ts", status: "M", added: 8, removed: 2 },
    { path: "desktop/b.ts", status: "A", added: 3, removed: 1 },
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
    return Promise.resolve({});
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

  it("renders a whisper-quiet 44px bar with title, Changes diff stats, Terminal, and Browser", async () => {
    const { wrapper } = startEngine();
    const onToggleTab = vi.fn();

    render(
      <CodeWorktreeBar
        sessionId={WORKTREE_SESSION.session_id}
        title=""
        lined={false}
        paneTab="terminal"
        browserLive
        onToggleTab={onToggleTab}
      />,
      { wrapper },
    );

    const bar = document.querySelector<HTMLElement>("[data-code-worktree-bar]");
    expect(bar).not.toBeNull();
    expect(bar).not.toHaveClass("border-b");
    expect(screen.getByRole("heading", { level: 1, name: "New thread" })).toBeVisible();

    expect(screen.queryByRole("button", { name: "Branch" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Commit" })).toBeNull();
    expect(screen.queryByText("Local")).toBeNull();

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Changes" })).toHaveTextContent("+11");
    });
    const changesBtn = screen.getByRole("button", { name: "Changes" });
    expect(changesBtn).toHaveAttribute("aria-pressed", "false");
    expect(changesBtn).toHaveTextContent("-3");

    const terminalBtn = screen.getByRole("button", { name: "Terminal" });
    expect(terminalBtn).toHaveAttribute("aria-pressed", "true");

    const browserBtn = screen.getByRole("button", { name: "Browser" });
    expect(browserBtn).toHaveAttribute("aria-pressed", "false");
    expect(browserBtn.querySelector(".bg-done")).not.toBeNull();

    const user = userEvent.setup();
    await user.click(changesBtn);
    await user.click(terminalBtn);
    await user.click(browserBtn);

    expect(onToggleTab).toHaveBeenNthCalledWith(1, "changes");
    expect(onToggleTab).toHaveBeenNthCalledWith(2, "terminal");
    expect(onToggleTab).toHaveBeenNthCalledWith(3, "browser");
  });

  it("shows thread title, border when lined, clean Changes label, and toggles Terminal on Cmd+J", async () => {
    const { wrapper } = startEngine({ files: [] });
    const onToggleTab = vi.fn();
    render(
      <CodeWorktreeBar
        sessionId={WORKTREE_SESSION.session_id}
        title="Polish top bar"
        lined
        paneTab="changes"
        onToggleTab={onToggleTab}
      />,
      { wrapper },
    );

    const bar = document.querySelector<HTMLElement>("[data-code-worktree-bar]");
    expect(bar).toHaveClass("border-b");
    expect(screen.getByRole("heading", { level: 1, name: "Polish top bar" })).toBeVisible();
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Changes" })).toHaveTextContent("Changes");
    });
    expect(screen.getByRole("button", { name: "Changes" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.queryByRole("button", { name: "Commit" })).toBeNull();

    fireEvent.keyDown(window, { key: "j", metaKey: true });
    expect(onToggleTab).toHaveBeenCalledWith("terminal");
  });
});

describe("CodeInvite (Serene Code Home)", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders 'What are we building?' with three engineering starters instead of the raw folder name", () => {
    const { wrapper } = startEngine();
    render(<NewChatInvite codeSession={WORKTREE_SESSION} />, { wrapper });

    const region = screen.getByRole("region", { name: "What are we building?" });
    expect(region).toBeVisible();
    expect(
      within(region).getByRole("heading", { level: 2, name: "What are we building?" }),
    ).toBeVisible();
    expect(within(region).queryByRole("heading", { name: "atlas" })).toBeNull();
    const list = within(region).getByRole("list", { name: "Start with" });
    expect(
      within(list)
        .getAllByRole("button")
        .map((b) => b.textContent),
    ).toEqual(["Explain this codebase", "Review my recent changes", "Find and fix a bug"]);
  });
});
