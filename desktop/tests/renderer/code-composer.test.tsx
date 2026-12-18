// Atlas Code's unified single-box composer controls: combined model and effort picker, reviewer,
// approval shield, shared RepoMenu and BranchMenu, Attach repo, and the Code Home invitation.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CodeSessionView, RpcMethod } from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import {
  AttachRepoButton,
  BranchMenu,
  CodeComposerInnerControls,
  RepoMenu,
  useCodeSessionControls,
} from "../../src/renderer/app/session/CodeComposerControls";
import { BoxHandlesContext, type BoxHandles } from "../../src/renderer/app/session/box-handle";
import { Composer } from "../../src/renderer/app/session/Composer";
import { NewChatInvite } from "../../src/renderer/app/session/new-chat-invite";
import { IDLE } from "../../src/renderer/store/turns";
import { createUnsent } from "../../src/renderer/store/unsent";
import { EngineClient } from "../../src/shared/engine-client";
import { DEV_SERVER, fakeBridge } from "./fake-bridge";
import { FakeComputer } from "./fake-grants";
import { openMainWindow } from "./open-main-window";

const SESSION: CodeSessionView = {
  session_id: "s1",
  workspace_root: "/work/atlas",
  approval_mode: "ask",
  branch: "main",
  repo: "atlas",
};

const REPO = { name: "orca", path: "/work/orca", branch: "dev" };

function startEngine() {
  window.atlas = fakeBridge({
    computer: new FakeComputer(),
    server: DEV_SERVER,
    checked: () => "signed-in",
  });
  const client = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
  });
  const reads: { method: string; params: unknown }[] = [];
  const writes: { method: string; params: Record<string, unknown> }[] = [];
  vi.spyOn(client, "request").mockImplementation(((method: RpcMethod, params: unknown) => {
    reads.push({ method, params });
    if (method === "model_key.get") return Promise.resolve({ model: "claude-sonnet" });
    if (method === "code_git.repos") return Promise.resolve({ repos: [REPO] });
    if (method === "code_git.worktrees")
      return Promise.resolve({
        root: "/work/atlas",
        worktrees: [{ path: "/work/atlas", branch: "main" }],
        branches: ["main", "feature"],
      });
    if (method === "code_git.status")
      return Promise.resolve({
        root: "/work/atlas",
        files: [{ path: "a.ts", status: "M", added: 4, removed: 1 }],
      });
    if (method === "code_session.skills") return Promise.resolve({ skills: [] });
    return Promise.reject(new Error(`unmocked ${method}`));
  }) as never);
  vi.spyOn(client, "once").mockImplementation(((
    method: string,
    params: Record<string, unknown>,
  ) => {
    writes.push({ method, params });
    return Promise.resolve({ session: { ...SESSION, ...params } });
  }) as never);
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queries}>
      <EngineContext value={client}>{children}</EngineContext>
    </QueryClientProvider>
  );
  return { wrapper, reads, writes };
}

/** The unified composer controls and shared header menus wired through useCodeSessionControls. */
function Wired({
  session = SESSION,
  onDetach,
  worktreeLabel,
}: {
  session?: CodeSessionView;
  onDetach?: () => void;
  worktreeLabel?: string;
}) {
  const code = useCodeSessionControls(session.session_id, onDetach);
  return (
    <>
      <CodeComposerInnerControls codeSession={session} usagePercent={34} onUpdate={code.onUpdate} />
      <RepoMenu codeSession={session} onUpdate={code.onUpdate} onDetach={code.onDetach} />
      <BranchMenu
        codeSession={session}
        sessionId={session.session_id}
        onUpdate={code.onUpdate}
        onSwitchBranch={code.onSwitchBranch}
        worktreeLabel={worktreeLabel}
      />
    </>
  );
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Atlas Code composer controls", () => {
  it("switches the approval mode through code_session.update", async () => {
    const { wrapper, writes } = startEngine();
    const user = userEvent.setup();
    render(<Wired />, { wrapper });
    expect(screen.getByRole("button", { name: "Approval" })).toHaveTextContent("Ask");

    for (const [name, mode] of [
      ["Plan: read-only", "plan"],
      ["Auto: run sandboxed edits & commands", "auto"],
    ] as const) {
      await user.click(screen.getByRole("button", { name: "Approval" }));
      await user.click(await screen.findByRole("menuitemradio", { name }));
      await waitFor(() =>
        expect(writes.at(-1)).toEqual({
          method: "code_session.update",
          params: { session_id: "s1", approval_mode: mode },
        }),
      );
    }
  });

  it("combines model and effort in a single picker", async () => {
    const { wrapper, writes } = startEngine();
    const user = userEvent.setup();
    const { rerender } = render(<Wired />, { wrapper });
    expect(screen.getByRole("button", { name: "Model and effort" })).toHaveTextContent("Default");

    // Pick effort from the combined dropdown.
    await user.click(screen.getByRole("button", { name: "Model and effort" }));
    await user.click(await screen.findByRole("menuitemradio", { name: "High" }));
    await waitFor(() =>
      expect(writes.at(-1)).toEqual({
        method: "code_session.update",
        params: { session_id: "s1", effort_override: "high" },
      }),
    );

    rerender(<Wired session={{ ...SESSION, effort_override: "medium" }} />);
    expect(screen.getByRole("button", { name: "Model and effort" })).toHaveTextContent(
      "Default · Medium",
    );

    await user.click(screen.getByRole("button", { name: "Model and effort" }));
    await user.click(await screen.findByRole("menuitemradio", { name: "Default" }));
    await waitFor(() =>
      expect(writes.at(-1)?.params).toEqual({ session_id: "s1", clear_effort_override: true }),
    );

    // Override and clear model in the same picker.
    rerender(<Wired session={{ ...SESSION, model_override: "gpt-5", effort_override: "high" }} />);
    expect(screen.getByRole("button", { name: "Model and effort" })).toHaveTextContent(
      "gpt-5 · High",
    );

    await user.click(screen.getByRole("button", { name: "Model and effort" }));
    await user.click(await screen.findByRole("menuitemradio", { name: /Default: claude-sonnet/ }));
    await waitFor(() =>
      expect(writes.at(-1)?.params).toEqual({ session_id: "s1", clear_model_override: true }),
    );

    await user.click(screen.getByRole("button", { name: "Model and effort" }));
    await user.type(await screen.findByRole("textbox", { name: "Model name" }), "o3{Enter}");
    await waitFor(() =>
      expect(writes.at(-1)?.params).toEqual({ session_id: "s1", model_override: "o3" }),
    );
  });

  it("turns the reviewer on with the default model and off again", async () => {
    const { wrapper, writes } = startEngine();
    const user = userEvent.setup();
    render(<Wired session={{ ...SESSION, advisor_model: "claude-sonnet" }} />, { wrapper });
    expect(screen.getByRole("button", { name: "Reviewer" })).toHaveTextContent("Reviewer: On");

    await user.click(screen.getByRole("button", { name: "Reviewer" }));
    await user.click(await screen.findByRole("menuitem", { name: "Off" }));
    await waitFor(() =>
      expect(writes.at(-1)?.params).toEqual({ session_id: "s1", clear_advisor_model: true }),
    );

    await user.click(screen.getByRole("button", { name: "Reviewer" }));
    await user.click(await screen.findByRole("menuitem", { name: /On: claude-sonnet/ }));
    await waitFor(() =>
      expect(writes.at(-1)?.params).toEqual({ session_id: "s1", advisor_model: "claude-sonnet" }),
    );
  });

  it("shows the Atlas Code badge and context ring with its percentage", () => {
    const { wrapper } = startEngine();
    render(<Wired />, { wrapper });
    expect(screen.getByText("Atlas Code")).toBeVisible();
    expect(screen.getByTitle("Estimated context window usage")).toHaveTextContent("34%");
  });

  it("checks out and creates branches through code_git.action and renders worktreeLabel", async () => {
    const { wrapper, writes } = startEngine();
    const user = userEvent.setup();
    render(<Wired worktreeLabel="spurdog" />, { wrapper });
    expect(screen.getByRole("button", { name: "Branch" })).toHaveTextContent("spurdog · main");

    await user.click(screen.getByRole("button", { name: "Branch" }));
    await user.click(await screen.findByRole("menuitem", { name: "feature" }));
    await waitFor(() =>
      expect(writes.at(-1)).toEqual({
        method: "code_git.action",
        params: { session_id: "s1", action: "checkout", branch: "feature" },
      }),
    );

    await user.click(screen.getByRole("button", { name: "Branch" }));
    await user.type(
      await screen.findByRole("textbox", { name: "New branch name" }),
      "fix-it{Enter}",
    );
    await waitFor(() =>
      expect(writes.at(-1)?.params).toEqual({
        session_id: "s1",
        action: "create_branch",
        branch: "fix-it",
      }),
    );
  });

  it("switches the workspace to a discovered repo and can detach it", async () => {
    const { wrapper, writes } = startEngine();
    const user = userEvent.setup();
    const onDetach = vi.fn();
    render(<Wired onDetach={onDetach} />, { wrapper });

    await user.click(screen.getByRole("button", { name: "Workspace" }));
    await user.click(await screen.findByRole("menuitem", { name: /orca/ }));
    await waitFor(() =>
      expect(writes.at(-1)?.params).toEqual({ session_id: "s1", workspace_root: "/work/orca" }),
    );

    await user.click(screen.getByRole("button", { name: "Workspace" }));
    await user.click(await screen.findByRole("menuitem", { name: "Detach repo" }));
    expect(onDetach).toHaveBeenCalledOnce();
  });

  it("attaches a repo picked from the list or typed", async () => {
    const { wrapper } = startEngine();
    const user = userEvent.setup();
    const onAttach = vi.fn();
    render(<AttachRepoButton onAttach={onAttach} compact />, { wrapper });

    await user.click(screen.getByRole("button", { name: "Attach repo" }));
    await user.click(await screen.findByRole("menuitem", { name: /orca/ }));
    expect(onAttach).toHaveBeenLastCalledWith("/work/orca");

    await user.click(screen.getByRole("button", { name: "Attach repo" }));
    await user.type(await screen.findByRole("textbox", { name: "Repo path" }), "/tmp/new{Enter}");
    expect(onAttach).toHaveBeenLastCalledWith("/tmp/new");
  });
});

describe("Composer in a code session", () => {
  const box = (codeSession: CodeSessionView | null) => (
    <Composer
      sessionId="s1"
      opened={0}
      unsent={createUnsent()}
      started={false}
      canSend
      turn={IDLE}
      onSend={() => true}
      onSendFiles={async () => ({ sessionId: "s1", files: [] })}
      onStop={() => undefined}
      codeSession={codeSession}
      usagePercent={12}
    />
  );

  it("keeps normal chat clean without code controls", () => {
    const { wrapper } = startEngine();
    render(box(null), { wrapper });
    expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveAttribute(
      "placeholder",
      "Talk to Atlas, or type",
    );
    expect(screen.queryByLabelText("Code workspace")).toBeNull();
    expect(screen.queryByRole("button", { name: "Approval" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Model and effort" })).toBeNull();
  });

  it("shows unified single-box controls inside the form and omits CodeWorkspaceStrip", () => {
    const { wrapper } = startEngine();
    render(box(SESSION), { wrapper });
    expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveAttribute(
      "placeholder",
      "Ask Atlas Code to read, edit, test, or review... (@file, /skill)",
    );
    expect(screen.queryByLabelText("Code workspace")).toBeNull();
    expect(screen.getByText("Atlas Code")).toBeVisible();
    expect(screen.getByRole("button", { name: "Approval" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Model and effort" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Reviewer" })).toBeVisible();
    expect(screen.getByTitle("Estimated context window usage")).toHaveTextContent("12%");
    expect(screen.getByRole("button", { name: "Send" })).toBeVisible();
  });
});

describe("an empty chat's invitation in a code session", () => {
  const CODE_STARTERS = [
    "Review uncommitted diff",
    "Run tests and checks",
    "Explain this architecture",
    "Plan a change",
  ];

  function invite(codeSession: CodeSessionView | null, put = vi.fn(() => true)) {
    const { wrapper } = startEngine();
    const box: BoxHandles = {
      attach: () => () => undefined,
      focus: () => undefined,
      put,
      stageMarkup: () => false,
    };
    render(
      <BoxHandlesContext value={box}>
        <NewChatInvite codeSession={codeSession} />
      </BoxHandlesContext>,
      { wrapper },
    );
    return put;
  }

  it("shows the worktree home heading and offers coding starter cards", async () => {
    const put = invite(SESSION);
    const region = screen.getByRole("region", { name: "atlas" });
    const starters = within(region).getByRole("list", { name: "Start with" });
    const buttons = within(starters).getAllByRole("button");
    expect(buttons).toHaveLength(CODE_STARTERS.length);
    for (const [index, title] of CODE_STARTERS.entries()) {
      expect(buttons[index]).toHaveTextContent(title);
    }
    expect(screen.queryByText("Research a company")).toBeNull();
    expect(screen.queryByText("Draft an email")).toBeNull();

    await userEvent.setup().click(buttons[0] as HTMLElement);
    expect(put).toHaveBeenLastCalledWith(
      "Review my current uncommitted git diff for bugs, edge cases, and polish.",
    );
  });

  it("keeps the day's invitation in a plain chat", async () => {
    const page = await openMainWindow();
    await page.user.click(screen.getByRole("button", { name: "Start a new chat" }));
    const region = await screen.findByRole("region", { name: "What should we work on?" });
    expect(within(region).getByText("Research a company")).toBeVisible();
    expect(within(region).getByText("Draft an email")).toBeVisible();
    for (const words of CODE_STARTERS) expect(within(region).queryByText(words)).toBeNull();
  });
});
