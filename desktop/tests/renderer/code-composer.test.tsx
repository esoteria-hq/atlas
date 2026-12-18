// Atlas Code's composer controls: the approval shield, model and reviewer, branch switcher, Attach
// repo, the effort picker, the box showing its workspace strip only while a chat is a code session,
// and the empty chat inviting coding starters.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CodeSessionView, RpcMethod } from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import {
  AttachRepoButton,
  CodeComposerInnerControls,
  CodeSessionHeaderBar,
  CodeWorkspaceStrip,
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

/** The strip and the box's controls wired as the composer wires them. */
function Wired({
  session = SESSION,
  onDetach,
}: {
  session?: CodeSessionView;
  onDetach?: () => void;
}) {
  const code = useCodeSessionControls(session, onDetach);
  return (
    <>
      <CodeComposerInnerControls codeSession={session} usagePercent={34} onUpdate={code.onUpdate} />
      <CodeWorkspaceStrip
        codeSession={session}
        sessionId={session.session_id}
        onUpdate={code.onUpdate}
        onSwitchBranch={code.onSwitchBranch}
        onDetach={code.onDetach}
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

  it("sets and clears the model override", async () => {
    const { wrapper, writes } = startEngine();
    const user = userEvent.setup();
    render(<Wired session={{ ...SESSION, model_override: "gpt-5" }} />, { wrapper });
    expect(screen.getByRole("button", { name: "Model" })).toHaveTextContent("gpt-5");

    await user.click(screen.getByRole("button", { name: "Model" }));
    await user.click(await screen.findByRole("menuitem", { name: /Default: claude-sonnet/ }));
    await waitFor(() =>
      expect(writes.at(-1)?.params).toEqual({ session_id: "s1", clear_model_override: true }),
    );

    await user.click(screen.getByRole("button", { name: "Model" }));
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

  it("shows the context ring with its percentage", () => {
    const { wrapper } = startEngine();
    render(<Wired />, { wrapper });
    expect(screen.getByTitle("Estimated context window usage")).toHaveTextContent("34%");
  });

  it("picks the effort beside the model and clears it back to the profile default", async () => {
    const { wrapper, writes } = startEngine();
    const user = userEvent.setup();
    const { rerender } = render(<Wired />, { wrapper });
    expect(screen.getByRole("button", { name: "Effort" })).toHaveTextContent("Effort: Default");

    for (const [name, effort] of [
      ["High", "high"],
      ["Low", "low"],
    ] as const) {
      await user.click(screen.getByRole("button", { name: "Effort" }));
      await user.click(await screen.findByRole("menuitem", { name }));
      await waitFor(() =>
        expect(writes.at(-1)).toEqual({
          method: "code_session.update",
          params: { session_id: "s1", effort_override: effort },
        }),
      );
    }

    rerender(<Wired session={{ ...SESSION, effort_override: "medium" }} />);
    expect(screen.getByRole("button", { name: "Effort" })).toHaveTextContent("Effort: Medium");
    await user.click(screen.getByRole("button", { name: "Effort" }));
    await user.click(await screen.findByRole("menuitem", { name: "Profile default" }));
    await waitFor(() =>
      expect(writes.at(-1)?.params).toEqual({ session_id: "s1", clear_effort_override: true }),
    );
  });

  it("checks out and creates branches through code_git.action", async () => {
    const { wrapper, writes } = startEngine();
    const user = userEvent.setup();
    render(<Wired />, { wrapper });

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
    expect(screen.getByText("This computer")).toBeVisible();
    expect(screen.getByText("Atlas Code")).toBeVisible();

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

  it("opens the Changes and Terminal panes from the header", async () => {
    const { wrapper } = startEngine();
    const user = userEvent.setup();
    const onOpenPane = vi.fn();
    render(<CodeSessionHeaderBar codeSession={SESSION} sessionId="s1" onOpenPane={onOpenPane} />, {
      wrapper,
    });
    expect(await screen.findByRole("button", { name: /Changes\s*\+4 -1/ })).toBeVisible();
    await user.click(screen.getByRole("button", { name: /Changes/ }));
    expect(onOpenPane).toHaveBeenLastCalledWith("changes");
    await user.click(screen.getByRole("button", { name: /Terminal/ }));
    expect(onOpenPane).toHaveBeenLastCalledWith("terminal");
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

  it("hides the workspace strip in a normal chat", () => {
    const { wrapper } = startEngine();
    render(box(null), { wrapper });
    expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveAttribute(
      "placeholder",
      "Talk to Atlas, or type",
    );
    expect(screen.queryByLabelText("Code workspace")).toBeNull();
    expect(screen.queryByRole("button", { name: "Approval" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Model" })).toBeNull();
  });

  it("shows the strip, the controls, and the code placeholder in a code session", () => {
    const { wrapper } = startEngine();
    render(box(SESSION), { wrapper });
    expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveAttribute(
      "placeholder",
      "Ask Atlas Code to read, edit, test, or review... (@file, /skill)",
    );
    expect(screen.getByLabelText("Code workspace")).toBeVisible();
    expect(screen.getByRole("button", { name: "Approval" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Model" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Reviewer" })).toBeVisible();
    expect(screen.getByTitle("Estimated context window usage")).toHaveTextContent("12%");
    expect(screen.getByRole("button", { name: "Send" })).toBeVisible();
  });
});

describe("an empty chat's invitation in a code session", () => {
  const CODE_STARTERS = [
    "Explain this repo",
    "Review uncommitted diff",
    "Fix a failing test",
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

  it("asks what to build, names the repo and branch, and offers coding starters", async () => {
    const put = invite(SESSION);
    const region = screen.getByRole("region", { name: "What should we build?" });
    expect(region).toHaveTextContent("atlas · main");
    const starters = within(region).getByRole("list", { name: "Start with" });
    expect(
      within(starters)
        .getAllByRole("button")
        .map((chip) => chip.textContent),
    ).toEqual(CODE_STARTERS);
    expect(screen.queryByText("Research a company")).toBeNull();
    expect(screen.queryByText("Draft an email")).toBeNull();

    await userEvent.setup().click(screen.getByRole("button", { name: "Review uncommitted diff" }));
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
