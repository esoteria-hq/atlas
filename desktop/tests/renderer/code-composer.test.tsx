// Atlas Code's calm composer controls: model/effort, approval, reviewer, context usage ring,
// quiet under-composer line (branch, workspace, Atlas Code), centered mode, and Attach repo.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  CodeGitActionResult,
  CodeGitWorktreeEntry,
  CodeSessionView,
  RpcMethod,
} from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import {
  AttachRepoButton,
  CodeComposerInnerControls,
  CodeUnderComposerLine,
  useCodeSessionControls,
} from "../../src/renderer/app/session/CodeComposerControls";
import { Composer } from "../../src/renderer/app/session/Composer";
import {
  contextBudgetForModel,
  contextUsedPercent,
} from "../../src/renderer/app/session/SessionPage";
import { ToastHost } from "../../src/renderer/components/toast";
import type { Reply, TranscriptMessage } from "../../src/renderer/store/chat";
import { runEventListener, usageInputTokens } from "../../src/renderer/store/chat-run-events";
import { createTranscript } from "../../src/renderer/store/chat-transcript";
import { IDLE } from "../../src/renderer/store/turns";
import { createUnsent } from "../../src/renderer/store/unsent";
import { EngineClient } from "../../src/shared/engine-client";
import { DEV_SERVER, fakeBridge } from "./fake-bridge";
import { FakeComputer } from "./fake-grants";

const SESSION: CodeSessionView = {
  session_id: "s1",
  workspace_root: "/work/atlas",
  approval_mode: "ask",
  branch: "main",
  repo: "atlas",
};

const REPO = { name: "orca", path: "/work/orca", branch: "dev" };

const HARNESSES = [
  { id: "atlas", name: "Atlas Code", kind: "atlas", installed: true },
  {
    id: "claude_code",
    name: "Claude Code",
    kind: "claude_code",
    command: "claude",
    installed: true,
  },
  { id: "codex", name: "Codex", kind: "codex", command: "codex", installed: false },
  { id: "pi", name: "Pi", kind: "pi", command: "pi", installed: true },
  {
    id: "acp:opencode",
    name: "OpenCode",
    kind: "acp",
    command: "opencode",
    installed: false,
  },
] as const;

function startEngine(options?: {
  worktrees?: CodeGitWorktreeEntry[];
  onGitAction?: (params: Record<string, unknown>) => CodeGitActionResult;
}) {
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
  const worktrees = options?.worktrees ?? [{ path: "/work/atlas", branch: "main", is_main: true }];
  vi.spyOn(client, "request").mockImplementation(((method: RpcMethod, params: unknown) => {
    reads.push({ method, params });
    if (method === "model_key.get") return Promise.resolve({ model: "claude-sonnet" });
    if (method === "code_git.repos") return Promise.resolve({ repos: [REPO] });
    if (method === "code_git.worktrees")
      return Promise.resolve({
        root: "/work/atlas",
        worktrees,
        branches: ["main", "feature"],
      });
    if (method === "code_git.status")
      return Promise.resolve({
        root: "/work/atlas",
        files: [{ path: "a.ts", status: "M", added: 4, removed: 1 }],
      });
    if (method === "code_session.skills") return Promise.resolve({ skills: [] });
    if (method === "code_session.harnesses") return Promise.resolve({ harnesses: [...HARNESSES] });
    if (method === "code_session.models")
      return Promise.resolve({
        default_model: "claude-sonnet",
        default_label: "claude-sonnet",
        default_source_label: "Claude plan",
        suggested_advisor_model: "gpt-5.4",
        models: [],
      });
    if (method === "code_device.list")
      return Promise.resolve({
        devices: [
          {
            device_id: null,
            name: "This computer",
            platform: "macos",
            kind: "local",
            online: true,
          },
        ],
        ssh_hosts: [],
        manual_command: "atlas connect --new --name <machine> --ssh",
      });
    return Promise.reject(new Error(`unmocked ${method}`));
  }) as never);
  vi.spyOn(client, "once").mockImplementation(((
    method: string,
    params: Record<string, unknown>,
  ) => {
    writes.push({ method, params });
    if (method === "code_git.action" && options?.onGitAction) {
      return Promise.resolve(options.onGitAction(params));
    }
    return Promise.resolve({ session: { ...SESSION, ...params } });
  }) as never);
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queries}>
      <EngineContext value={client}>
        {children}
        <ToastHost />
      </EngineContext>
    </QueryClientProvider>
  );
  return { wrapper, reads, writes };
}

/** The calm composer controls and under-line wired through useCodeSessionControls. */
function Wired({
  session = SESSION,
  onDetach,
}: {
  session?: CodeSessionView;
  onDetach?: () => void;
}) {
  const code = useCodeSessionControls(session.session_id, onDetach);
  return (
    <>
      <CodeComposerInnerControls
        codeSession={session}
        context={{ usedTokens: 34_000, budgetTokens: 100_000, percent: 34, measured: true }}
        onUpdate={code.onUpdate}
      />
      <CodeUnderComposerLine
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

  it("switches reviewer between Auto Fusion, Off, and reviewer effort inside Model and effort", async () => {
    const { wrapper, writes } = startEngine();
    const user = userEvent.setup();
    render(
      <Wired
        session={{
          ...SESSION,
          advisor_model: "claude-sonnet",
          suggested_advisor_model: "claude-opus-5-5",
        }}
      />,
      { wrapper },
    );
    expect(screen.queryByRole("button", { name: "Reviewer" })).toBeNull();

    await user.click(screen.getByRole("button", { name: "Model and effort" }));
    await user.click(await screen.findByRole("menuitem", { name: "Off" }));
    await waitFor(() =>
      expect(writes.at(-1)?.params).toEqual({ session_id: "s1", clear_advisor_model: true }),
    );

    await user.click(screen.getByRole("button", { name: "Model and effort" }));
    await user.click(
      await screen.findByRole("menuitem", { name: /Auto \(Fusion\) · claude-opus-5-5/ }),
    );
    await waitFor(() =>
      expect(writes.at(-1)?.params).toEqual({ session_id: "s1", advisor_model: "auto" }),
    );

    await user.click(screen.getByRole("button", { name: "Model and effort" }));
    const reviewerEffortGroup = await screen.findByRole("group", { name: "Reviewer effort" });
    await user.click(
      within(reviewerEffortGroup).getByRole("menuitemradio", { name: "Max (Default)" }),
    );
    await waitFor(() =>
      expect(writes.at(-1)?.params).toEqual({ session_id: "s1", clear_advisor_effort: true }),
    );

    await user.click(screen.getByRole("button", { name: "Model and effort" }));
    const reviewerEffortGroup2 = await screen.findByRole("group", { name: "Reviewer effort" });
    await user.click(within(reviewerEffortGroup2).getByRole("menuitemradio", { name: "High" }));
    await waitFor(() =>
      expect(writes.at(-1)?.params).toEqual({ session_id: "s1", advisor_effort: "high" }),
    );
  });

  it("shows the quiet Atlas Code under-line and context ring with its percentage", () => {
    const { wrapper } = startEngine();
    render(<Wired />, { wrapper });
    expect(screen.getByRole("button", { name: "Harness" })).toHaveTextContent("Atlas Code");
    expect(screen.getByRole("button", { name: "Usage" })).toHaveAttribute(
      "title",
      "Context: 34k/100k (34%)",
    );
  });

  it("lazily lists harnesses, switches installed ones, and disables uninstalled ones", async () => {
    const { wrapper, reads, writes } = startEngine();
    const user = userEvent.setup();
    render(<Wired />, { wrapper });

    expect(reads.some((call) => call.method === "code_session.harnesses")).toBe(false);
    expect(screen.getByRole("button", { name: "Harness" })).toHaveTextContent("Atlas Code");

    await user.click(screen.getByRole("button", { name: "Harness" }));
    await waitFor(() =>
      expect(reads.some((call) => call.method === "code_session.harnesses")).toBe(true),
    );
    expect(await screen.findByRole("menuitem", { name: "External harnesses" })).toHaveAttribute(
      "aria-disabled",
      "true",
    );

    const claudeItem = await screen.findByRole("menuitem", { name: /Claude Code/ });
    expect(claudeItem).toHaveTextContent("Ready");
    expect(claudeItem).not.toHaveAttribute("aria-disabled", "true");

    const codexItem = screen.getByRole("menuitem", { name: /Codex/ });
    expect(codexItem).toHaveTextContent("Not installed");
    expect(codexItem).toHaveAttribute("aria-disabled", "true");
    expect(codexItem).toHaveAttribute("title", "Install `codex` to use Codex");

    const opencodeItem = screen.getByRole("menuitem", { name: /OpenCode/ });
    expect(opencodeItem).toHaveTextContent("Not installed");
    expect(opencodeItem).toHaveAttribute("aria-disabled", "true");
    expect(opencodeItem).toHaveAttribute("title", "Install `opencode` to use OpenCode");

    await user.click(codexItem);
    expect(writes).toHaveLength(0);

    await user.click(claudeItem);
    await waitFor(() =>
      expect(writes.at(-1)).toEqual({
        method: "code_session.update",
        params: { session_id: "s1", harness: "claude_code" },
      }),
    );
  });

  it("shows the Fusion reviewer section for all harnesses including external harnesses", async () => {
    const { wrapper, writes } = startEngine();
    const user = userEvent.setup();
    const { rerender } = render(<Wired session={{ ...SESSION, harness: "claude_code" }} />, {
      wrapper,
    });
    expect(screen.queryByRole("button", { name: "Reviewer" })).toBeNull();
    expect(screen.getByRole("button", { name: "Model and effort" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Approval" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Branch" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Workspace" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Harness" })).toHaveTextContent("Claude Code");

    await user.click(screen.getByRole("button", { name: "Model and effort" }));
    expect(await screen.findByRole("menuitem", { name: /Reviewer/ })).toBeVisible();
    expect(screen.getByText(/Cross-family review over the diff/i)).toBeVisible();
    await user.click(await screen.findByRole("menuitem", { name: /Auto \(Fusion\)/ }));
    await waitFor(() =>
      expect(writes.at(-1)?.params).toEqual({ session_id: "s1", advisor_model: "auto" }),
    );

    rerender(<Wired session={{ ...SESSION, harness: "codex" }} />);
    expect(screen.getByRole("button", { name: "Harness" })).toHaveTextContent("Codex");
    await user.click(screen.getByRole("button", { name: "Model and effort" }));
    expect(await screen.findByRole("menuitem", { name: /Reviewer/ })).toBeVisible();
    await user.keyboard("{Escape}");

    rerender(<Wired session={{ ...SESSION, harness: "antigravity" }} />);
    expect(screen.getByRole("button", { name: "Harness" })).toHaveTextContent("Antigravity");
    await user.click(screen.getByRole("button", { name: "Model and effort" }));
    expect(await screen.findByRole("menuitem", { name: /Reviewer/ })).toBeVisible();
    await user.keyboard("{Escape}");

    rerender(<Wired session={{ ...SESSION, harness: "acp:opencode" }} />);
    expect(screen.getByRole("button", { name: "Harness" })).toHaveTextContent("OpenCode");
    await user.click(screen.getByRole("button", { name: "Model and effort" }));
    expect(await screen.findByRole("menuitem", { name: /Reviewer/ })).toBeVisible();
    await user.keyboard("{Escape}");

    rerender(<Wired session={{ ...SESSION, harness: "acp:goose" }} />);
    expect(screen.getByRole("button", { name: "Harness" })).toHaveTextContent("goose");

    rerender(<Wired session={{ ...SESSION, harness: "atlas" }} />);
    expect(screen.queryByRole("button", { name: "Reviewer" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Model and effort" }));
    expect(await screen.findByRole("menuitem", { name: "Reviewer" })).toBeVisible();
    await user.keyboard("{Escape}");
    expect(screen.getByRole("button", { name: "Harness" })).toHaveTextContent("Atlas Code");
  });

  it("checks out and creates branches through code_git.action with short branch label", async () => {
    const { wrapper, writes } = startEngine();
    const user = userEvent.setup();
    render(<Wired session={{ ...SESSION, branch: "vivek/really-long-feature-branch" }} />, {
      wrapper,
    });
    expect(screen.getByRole("button", { name: "Branch" })).toHaveTextContent(
      "really-long-feature-branch",
    );
    expect(screen.getByTitle("atlas · vivek/really-long-feature-branch")).toBeVisible();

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

  it("creates a new worktree and switches the session workspace into it", async () => {
    const { wrapper, writes } = startEngine({
      onGitAction: (params) => ({
        ok: true,
        action: "worktree_create",
        branch: String(params.branch ?? ""),
        worktree_path: "/work/atlas-wt-feature-ui",
        summary: "Created worktree.",
      }),
    });
    const user = userEvent.setup();
    render(<Wired />, { wrapper });

    await user.click(screen.getByRole("button", { name: "Branch" }));
    await user.type(
      await screen.findByRole("textbox", { name: "New worktree branch" }),
      "feature-ui{Enter}",
    );

    await waitFor(() =>
      expect(writes).toEqual([
        {
          method: "code_git.action",
          params: { session_id: "s1", action: "worktree_create", branch: "feature-ui" },
        },
        {
          method: "code_session.update",
          params: { session_id: "s1", workspace_root: "/work/atlas-wt-feature-ui" },
        },
      ]),
    );
  });

  it("removes an inactive secondary worktree without switching workspace, never the active or main one", async () => {
    const { wrapper, writes } = startEngine({
      worktrees: [
        { path: "/work/atlas", branch: "main", is_main: true },
        { path: "/work/atlas-active", branch: "active-branch" },
        { path: "/work/atlas-old", branch: "old-branch" },
      ],
      onGitAction: (params) => ({
        ok: true,
        action: "worktree_remove",
        worktree_path: String(params.worktree_path ?? ""),
        summary: "Removed worktree.",
      }),
    });
    const user = userEvent.setup();
    render(<Wired session={{ ...SESSION, workspace_root: "/work/atlas-active" }} />, { wrapper });

    await user.click(screen.getByRole("button", { name: "Branch" }));
    const removeOld = await screen.findByRole("button", { name: "Remove worktree atlas-old" });
    expect(screen.queryByRole("button", { name: "Remove worktree atlas" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Remove worktree atlas-active" })).toBeNull();

    await user.click(removeOld);
    await waitFor(() =>
      expect(writes).toEqual([
        {
          method: "code_git.action",
          params: {
            session_id: "s1",
            action: "worktree_remove",
            worktree_path: "/work/atlas-old",
          },
        },
      ]),
    );
    expect(writes.some((call) => call.method === "code_session.update")).toBe(false);
  });

  it("surfaces worktree errors without switching workspace", async () => {
    const { wrapper, writes } = startEngine({
      worktrees: [
        { path: "/work/atlas", branch: "main", is_main: true },
        { path: "/work/atlas-dirty", branch: "dirty" },
      ],
      onGitAction: (params) => {
        if (params.action === "worktree_create") {
          return {
            ok: false,
            action: "worktree_create",
            summary: "branch already checked out elsewhere",
          };
        }
        return {
          ok: false,
          action: "worktree_remove",
          summary: "worktree contains modified or untracked files",
        };
      },
    });
    const user = userEvent.setup();
    render(<Wired />, { wrapper });

    await user.click(screen.getByRole("button", { name: "Branch" }));
    await user.type(
      await screen.findByRole("textbox", { name: "New worktree branch" }),
      "taken{Enter}",
    );
    expect(await screen.findByRole("status")).toHaveTextContent(
      "branch already checked out elsewhere",
    );
    expect(writes.some((call) => call.method === "code_session.update")).toBe(false);

    await user.click(screen.getByRole("button", { name: "Branch" }));
    await user.click(await screen.findByRole("button", { name: "Remove worktree atlas-dirty" }));
    expect(await screen.findByRole("status")).toHaveTextContent(
      "worktree contains modified or untracked files",
    );
    expect(writes.some((call) => call.method === "code_session.update")).toBe(false);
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
  const box = (codeSession: CodeSessionView | null, centered = false) => (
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
      contextUsage={{ usedTokens: 12_000, budgetTokens: 100_000, percent: 12, measured: true }}
      centered={centered}
    />
  );

  it("keeps normal chat clean without code controls or under-line", () => {
    const { wrapper } = startEngine();
    const { container } = render(box(null), { wrapper });
    expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveAttribute(
      "placeholder",
      "Talk to Atlas, or type",
    );
    expect(container.querySelector("[data-code-under-line]")).toBeNull();
    expect(screen.queryByRole("button", { name: "Approval" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Model and effort" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Branch" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Workspace" })).toBeNull();
  });

  it("shows calm controls inside the form and quiet under-line beneath it", () => {
    const { wrapper } = startEngine();
    const { container } = render(box(SESSION), { wrapper });
    expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveAttribute(
      "placeholder",
      "Ask Atlas Code to read, edit, test, or review… (@file, /skill)",
    );
    const form = container.querySelector("form");
    const underLine = container.querySelector("[data-code-under-line]");
    expect(form).not.toBeNull();
    expect(underLine).not.toBeNull();
    expect(form?.contains(underLine)).toBe(false);
    expect(form?.textContent).not.toContain("Atlas Code");
    expect(underLine?.textContent).toContain("Atlas Code");
    expect(screen.getByRole("button", { name: "Model and effort" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Approval" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Reviewer" })).toBeNull();
    expect(screen.getByRole("button", { name: "Branch" })).toHaveTextContent("main");
    expect(screen.getByRole("button", { name: "Workspace" })).toHaveTextContent("atlas");
    expect(screen.getByRole("button", { name: "Usage" })).toHaveAttribute(
      "title",
      "Context: 12k/100k (12%)",
    );
    expect(screen.getByRole("button", { name: "Send" })).toBeVisible();
  });

  it("supports centered mode without sticky bottom chrome", () => {
    const { wrapper } = startEngine();
    const { container } = render(box(SESSION, true), { wrapper });
    const root = container.querySelector("[data-composer-centered]");
    expect(root).not.toBeNull();
    expect(root?.className).not.toContain("sticky");
    expect(container.querySelector("form")?.className).toContain("shadow-sheet");
    expect(screen.getByRole("textbox", { name: "Message Atlas" }).className).toContain(
      "min-h-[44px]",
    );
  });
});

describe("contextUsedPercent", () => {
  const userMessage = (text: string): TranscriptMessage => ({
    id: "m1",
    role: "rep",
    text,
    messageId: 1,
    compacted: false,
    sentAt: 1,
    files: [],
  });

  const atlasReply = (more: Partial<Reply> = {}): Reply => ({
    id: "m2",
    role: "atlas",
    parts: [],
    status: "complete",
    error: null,
    note: null,
    thought: null,
    thoughts: [],
    thoughtSeconds: null,
    thoughtStartedAt: null,
    handoff: null,
    sentAt: 1,
    changedAt: 1,
    rating: null,
    callIds: [],
    waiting: null,
    ...more,
  });

  it("returns 0% for an empty transcript", () => {
    expect(contextUsedPercent([], SESSION)).toBe(0);
  });

  it("records real input tokens on message.complete and scales against the active model context budget", () => {
    const transcript = createTranscript("open");
    transcript.update(() => ({
      sessionId: "s1",
      messages: [userMessage("Inspect this repo"), atlasReply({ status: "streaming" })],
    }));
    const onEvent = runEventListener(transcript, {
      showsRun: () => true,
      readAgain: () => undefined,
    });
    const usage = {
      input_tokens: 15_436,
      cached_tokens: 40_000,
      cache_write_tokens: 0,
      output_tokens: 512,
      reasoning_tokens: 128,
      cost_usd: 0.01,
    };
    expect(usageInputTokens(usage)).toBe(55_436);

    onEvent({
      type: "message.complete",
      session_id: "s1",
      seq: 1,
      payload: { status: "complete", text: "Done.", usage },
    });

    const state = transcript.$chat.get();
    expect(state.lastInputTokens).toBe(55_436);

    expect(contextBudgetForModel("gpt-6-luna")).toBe(512_000);
    expect(contextBudgetForModel("gpt-5.6-luna")).toBe(512_000);
    expect(contextBudgetForModel("deepseek-chat")).toBe(1_000_000);
    expect(contextBudgetForModel("kimi-k2")).toBe(1_000_000);
    expect(contextBudgetForModel("claude-sonnet")).toBe(200_000);

    expect(
      contextUsedPercent(
        state.messages,
        { ...SESSION, model_override: "gpt-6-luna" },
        null,
        state.lastInputTokens,
      ),
    ).toBe(11);
    expect(
      contextUsedPercent(
        state.messages,
        { ...SESSION, model_override: "deepseek-chat" },
        null,
        state.lastInputTokens,
      ),
    ).toBe(6);
    expect(
      contextUsedPercent(state.messages, SESSION, "claude-sonnet", state.lastInputTokens),
    ).toBe(28);
  });

  it("keeps measured input tokens from prior turns while a newer turn streams", () => {
    const messages: TranscriptMessage[] = [
      userMessage("First turn"),
      atlasReply(),
      userMessage("Second turn"),
      atlasReply({
        status: "streaming",
        parts: [{ kind: "text", text: "x".repeat(40_000) }],
      }),
    ];

    // 55_436 + ~10_000 trailing tokens => ~65_436 / 512_000 => 13%.
    expect(
      contextUsedPercent(messages, { ...SESSION, model_override: "gpt-6-luna" }, null, 55_436),
    ).toBe(13);
  });

  it("estimates from tool outputs, diffs, and thoughts when usage is not yet reported, clamped to 1..99", () => {
    const active: TranscriptMessage[] = [
      userMessage("Run tests and fix the diff"),
      atlasReply({
        status: "streaming",
        thoughtDetails: [{ text: "Checking", detail: "a".repeat(20_000) }],
        parts: [
          {
            kind: "tool",
            callId: "c1",
            name: "CodeEdit",
            arguments: { path: "src/app.ts" },
            doing: "Editing",
            did: "Edited",
            state: "done",
            summary: "Updated",
            waiting: null,
            at: null,
            infoCards: [],
            detail: { kind: "edit", path: "src/app.ts", diff: "+".repeat(80_000) },
          },
          {
            kind: "tool",
            callId: "c2",
            name: "CodeShell",
            arguments: { command: "bun test" },
            doing: "Running",
            did: "Ran",
            state: "done",
            summary: "Passed",
            waiting: null,
            at: null,
            infoCards: [],
            detail: { kind: "shell", output: "o".repeat(80_000) },
          },
        ],
      }),
    ];

    // 8_000 baseline + ~45_000 estimated tokens => ~53_000 / 512_000 => 10%.
    expect(contextUsedPercent(active, { ...SESSION, model_override: "gpt-6-luna" })).toBe(10);

    // Small active session clamps to at least 1%.
    expect(
      contextUsedPercent([userMessage("hi")], { ...SESSION, model_override: "deepseek-chat" }),
    ).toBe(1);

    // Overflow clamps at 99%.
    expect(
      contextUsedPercent(
        [userMessage("big"), atlasReply()],
        { ...SESSION, model_override: "gpt-6-luna" },
        null,
        900_000,
      ),
    ).toBe(99);
  });
});
