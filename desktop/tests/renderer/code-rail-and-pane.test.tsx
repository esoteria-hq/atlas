// Atlas Code in the rail and the side pane: coding threads grouped by repository in a Code section
// above Chats (a regular chat stays under Chats), a new thread from a repository's +, and the side
// pane's Changes (files, unified diff, stage, commit) and Terminal (shell output from the chat).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { atom } from "nanostores";
import { afterEach, describe, expect, it } from "vitest";
import type {
  CodeGitFileEntry,
  CodeSessionBadge,
  CodeSessionGitActionParams,
  CodeSessionView,
} from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import type { ChatStores } from "../../src/renderer/app/session/chat-context";
import { ChatContext } from "../../src/renderer/app/session/chat-context";
import { CodeWorkspacePane } from "../../src/renderer/app/session/CodeWorkspacePane";
import type { Reply, ToolStep } from "../../src/renderer/store/chat";
import type { CodeWorkspaceTab } from "../../src/renderer/store/side-pane";
import type { EngineClient } from "../../src/shared/engine-client";
import { FakeEngine } from "./fake-engine";
import { openSessionPage } from "./open-session";

const ATLAS = "/Users/dev/src/atlas";
const SITE = "/Users/dev/src/site";

const railNav = () => screen.getByRole("navigation", { name: "Atlas" });
const codeSection = () => screen.getByRole("region", { name: "Code" });
const codeGroup = () => within(codeSection()).getByRole("group", { name: "Code" });
const chatsGroup = () => screen.getByRole("group", { name: "Chats" });
const switchRailMode = async (user: ReturnType<typeof userEvent.setup>, mode: "Chat" | "Code") => {
  await user.click(within(railNav()).getByRole("button", { name: mode }));
};

function codeEngine(badges: Record<string, CodeSessionBadge>, bound: CodeSessionView[] = []) {
  const engine = new FakeEngine();
  const created: string[] = [];
  const createdParams: {
    workspace_root: string;
    device_id?: string | null;
    create_worktree?: boolean;
  }[] = [];
  engine.handlers["session.list"] = (_params, { answer }) =>
    answer({
      sessions: engine.stored
        .listed()
        .map((entry) => ({ ...entry, code: badges[entry.id] ?? null })),
    });
  engine.handlers["code_session.list"] = (_params, { answer }) => answer({ sessions: bound });
  engine.handlers["code_session.create"] = (params, { answer }) => {
    const id = `code-new-${created.length + 1}`;
    created.push(params.workspace_root);
    createdParams.push({
      workspace_root: params.workspace_root,
      ...(params.device_id !== undefined ? { device_id: params.device_id } : {}),
      ...(params.create_worktree !== undefined ? { create_worktree: params.create_worktree } : {}),
    });
    engine.stored.session(id);
    const branch = params.create_worktree ? "atlas/wt-new" : "atlas/new";
    badges[id] = { workspace: params.workspace_root, branch };
    answer({
      session: {
        session_id: id,
        workspace_root: params.workspace_root,
        device_id: params.device_id ?? null,
        branch,
        approval_mode: "ask",
      },
      epoch: "fake-epoch",
    });
  };
  return { engine, created, createdParams };
}

describe("the rail's Code section", () => {
  afterEach(() => {
    localStorage.clear();
    sessionStorage.clear();
  });

  it("groups coding threads by repository in Code mode, and keeps regular chats under Chats", async () => {
    const { engine } = codeEngine(
      {
        "code-1": { workspace: ATLAS, branch: "fix/flaky-test" },
        "code-2": { workspace: SITE, branch: "main" },
      },
      [{ session_id: "code-empty", workspace_root: ATLAS, branch: "feat/x", approval_mode: "ask" }],
    );
    engine.seed("chat-1", [["rep", "Plan the offsite"]], "Offsite plan");
    engine.seed("code-1", [["rep", "Fix the flaky test"]], "Fix flaky test");
    engine.seed("code-2", [["rep", "Add retries"]], "Add retries");
    const { user } = await openSessionPage(engine);

    expect(within(chatsGroup()).getByRole("button", { name: "Offsite plan" })).toBeInTheDocument();
    expect(within(chatsGroup()).queryByRole("button", { name: "Fix flaky test" })).toBeNull();
    expect(within(chatsGroup()).queryByRole("button", { name: "Add retries" })).toBeNull();

    await switchRailMode(user, "Code");

    const atlas = await waitFor(() => {
      const repo = codeGroup().querySelector<HTMLElement>(`[data-rail-repo="${ATLAS}"]`);
      expect(repo).not.toBeNull();
      return repo as HTMLElement;
    });
    expect(within(atlas).getByText("atlas")).toBeInTheDocument();
    const flakyBtn = within(atlas).getByRole("button", { name: "Fix flaky test" });
    expect(flakyBtn).toBeInTheDocument();
    expect(flakyBtn).toHaveAttribute("title", "atlas · fix/flaky-test");
    // A thread with no message yet shows at once under its repository.
    expect(within(atlas).getByRole("button", { name: "New thread" })).toBeInTheDocument();
    const site = codeGroup().querySelector<HTMLElement>(`[data-rail-repo="${SITE}"]`);
    expect(site && within(site).getByRole("button", { name: "Add retries" })).toBeTruthy();

    await switchRailMode(user, "Chat");
    expect(within(chatsGroup()).getByRole("button", { name: "Offsite plan" })).toBeInTheDocument();
  });

  it("groups worktrees under their canonical repo, formats subtitles, and collapses groups", async () => {
    const SPURDOG = "/Users/dev/orca/atlas/spurdog";
    const KESTREL = "/Users/dev/orca/atlas/kestrel";
    const LONG_BRANCH = "vivek/redesign-worktree-sidebar";
    const { engine } = codeEngine(
      {
        "code-1": { workspace: SPURDOG, branch: LONG_BRANCH },
        "code-2": { workspace: KESTREL, branch: "main" },
      },
      [
        {
          session_id: "code-1",
          workspace_root: SPURDOG,
          repo: "esoteria-hq/atlas",
          branch: LONG_BRANCH,
          approval_mode: "ask",
        },
        {
          session_id: "code-2",
          workspace_root: KESTREL,
          repo: "esoteria-hq/atlas",
          branch: "main",
          approval_mode: "ask",
        },
      ],
    );
    engine.seed("code-1", [["rep", "Polish sidebar"]], "Polish sidebar");
    engine.seed("code-2", [["rep", "Check build"]], "Check build");
    const { user } = await openSessionPage(engine);
    await switchRailMode(user, "Code");

    const atlas = await waitFor(() => {
      const repo = codeGroup().querySelector<HTMLElement>('[data-rail-repo="esoteria-hq/atlas"]');
      expect(repo).not.toBeNull();
      return repo as HTMLElement;
    });
    const toggle = within(atlas).getByRole("button", { name: "atlas" });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(within(atlas).getByRole("button", { name: "Polish sidebar" })).toHaveAttribute(
      "title",
      `spurdog · ${LONG_BRANCH}`,
    );
    expect(within(atlas).getByRole("button", { name: "Check build" })).toHaveAttribute(
      "title",
      "kestrel · main",
    );

    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(within(atlas).queryByRole("button", { name: "Polish sidebar" })).toBeNull();

    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(within(atlas).getByRole("button", { name: "Polish sidebar" })).toBeInTheDocument();
  });

  it("starts a coding thread in a repository from its + and opens it", async () => {
    const { engine, created } = codeEngine({ "code-1": { workspace: ATLAS, branch: "main" } });
    engine.seed("code-1", [["rep", "Fix the flaky test"]], "Fix flaky test");
    const { user } = await openSessionPage(engine);
    await switchRailMode(user, "Code");

    await user.click(
      await within(codeSection()).findByRole("button", { name: "New coding thread in atlas" }),
    );

    await waitFor(() => expect(created).toEqual([ATLAS]));
    const opened = await within(codeGroup()).findByRole("button", { name: "New thread" });
    await waitFor(() => expect(opened).toHaveAttribute("aria-current", "page"));
  });

  it("shows a quiet Code header with a way to attach a repository when there are none", async () => {
    const { engine, created } = codeEngine({});
    engine.seed("chat-1", [["rep", "Plan the offsite"]], "Offsite plan");
    const { user } = await openSessionPage(engine);
    await switchRailMode(user, "Code");

    await user.click(
      await within(codeSection()).findByRole("button", { name: "Attach a repo to code" }),
    );
    await user.type(screen.getByRole("textbox", { name: "Local folder path" }), SITE);
    const picker = screen.getByRole("dialog", { name: "Open a repository" });
    await user.click(within(picker).getByRole("button", { name: "Open" }));

    await waitFor(() => expect(created).toEqual([SITE]));
  });

  it("separates repos by machine, shows a remote machine badge, and passes device_id on + and RepoPicker", async () => {
    const REMOTE_ATLAS = "/srv/src/atlas";
    const { engine, createdParams } = codeEngine(
      {
        "code-local": { workspace: ATLAS, branch: "main" },
        "code-remote": { workspace: REMOTE_ATLAS, branch: "gpu-dev" },
      },
      [
        {
          session_id: "code-local",
          workspace_root: ATLAS,
          repo: "esoteria-hq/atlas",
          branch: "main",
          approval_mode: "ask",
        },
        {
          session_id: "code-remote",
          workspace_root: REMOTE_ATLAS,
          repo: "esoteria-hq/atlas",
          branch: "gpu-dev",
          device_id: "dev-gpu",
          device_name: "gpu-box",
          approval_mode: "ask",
        },
      ],
    );
    engine.handlers["code_device.list"] = (_params, { answer }) =>
      answer({
        devices: [
          {
            device_id: null,
            name: "This computer",
            platform: "macos",
            kind: "local",
            online: true,
          },
          {
            device_id: "dev-gpu",
            name: "gpu-box",
            platform: "linux",
            kind: "ssh",
            online: true,
            ssh_host: "gpu-box",
          },
        ],
        ssh_hosts: [],
      });
    engine.handlers["code_git.repos"] = (params, { answer }) => {
      if (params.device_id === "dev-gpu") {
        answer({
          repos: [{ name: "trainer", path: "/srv/trainer", branch: "main", device_id: "dev-gpu" }],
        });
        return;
      }
      answer({ repos: [{ name: "local-repo", path: "/Users/dev/local-repo", branch: "main" }] });
    };
    engine.seed("code-local", [["rep", "Local task"]], "Local task");
    engine.seed("code-remote", [["rep", "Remote task"]], "Remote task");
    const { user } = await openSessionPage(engine);
    await switchRailMode(user, "Code");

    const localGroup = await waitFor(() => {
      const el = codeGroup().querySelector<HTMLElement>('[data-rail-repo="esoteria-hq/atlas"]');
      expect(el).not.toBeNull();
      return el as HTMLElement;
    });
    const remoteGroup = await waitFor(() => {
      const el = codeGroup().querySelector<HTMLElement>(
        '[data-rail-repo="dev-gpu::esoteria-hq/atlas"]',
      );
      expect(el).not.toBeNull();
      return el as HTMLElement;
    });

    expect(within(localGroup).getByRole("button", { name: "Local task" })).toBeInTheDocument();
    expect(within(localGroup).queryByText("gpu-box")).toBeNull();
    expect(within(remoteGroup).getByRole("button", { name: "Remote task" })).toBeInTheDocument();
    expect(within(remoteGroup).getByText("gpu-box")).toBeInTheDocument();

    // Clicking + on the remote repo passes device_id to code_session.create.
    await user.click(
      within(remoteGroup).getByRole("button", { name: "New coding thread in atlas" }),
    );
    await waitFor(() =>
      expect(createdParams.at(-1)).toEqual({
        workspace_root: REMOTE_ATLAS,
        device_id: "dev-gpu",
      }),
    );

    // Opening the + RepoPicker and switching to gpu-box queries remote repos and creates
    // on dev-gpu.
    await user.click(within(codeSection()).getByRole("button", { name: "Attach a repository" }));
    const picker = await screen.findByRole("dialog", { name: "Open a repository" });
    await user.click(within(picker).getByRole("button", { name: "Machine" }));
    await user.click(await screen.findByRole("menuitem", { name: /gpu-box/ }));

    const trainerBtn = await within(picker).findByRole("button", { name: /trainer/ });
    await user.click(trainerBtn);
    await waitFor(() =>
      expect(createdParams.at(-1)).toEqual({
        workspace_root: "/srv/trainer",
        device_id: "dev-gpu",
      }),
    );
  });

  it("shows live working and needs-approval indicators, non-main branch pills, 1-click new worktree, and split toggle", async () => {
    const { engine, createdParams } = codeEngine(
      {
        "code-main": { workspace: ATLAS, branch: "main" },
        "code-wt": { workspace: "/Users/dev/src/.atlas-worktrees/atlas-auth", branch: "feat/auth" },
        "code-wait": {
          workspace: "/Users/dev/src/.atlas-worktrees/atlas-tests",
          branch: "fix/tests",
        },
      },
      [
        {
          session_id: "code-main",
          workspace_root: ATLAS,
          repo: "esoteria-hq/atlas",
          branch: "main",
          approval_mode: "ask",
          title: "Main thread",
        },
        {
          session_id: "code-wt",
          workspace_root: "/Users/dev/src/.atlas-worktrees/atlas-auth",
          repo: "esoteria-hq/atlas",
          branch: "feat/auth",
          approval_mode: "ask",
          title: "Auth worktree",
        },
        {
          session_id: "code-wait",
          workspace_root: "/Users/dev/src/.atlas-worktrees/atlas-tests",
          repo: "esoteria-hq/atlas",
          branch: "fix/tests",
          approval_mode: "ask",
          title: "Tests worktree",
        },
      ],
    );
    engine.handlers["session.marks"] = (_params, { answer }) =>
      answer({
        marks: {
          "code-wt": "working",
          "code-wait": "needs_you",
        },
      });
    engine.handlers["code_session.get"] = (params, { answer }) =>
      answer({
        session:
          params.session_id === "code-main"
            ? {
                session_id: "code-main",
                workspace_root: ATLAS,
                repo: "esoteria-hq/atlas",
                branch: "main",
                approval_mode: "ask",
              }
            : params.session_id === "code-wt"
              ? {
                  session_id: "code-wt",
                  workspace_root: "/Users/dev/src/.atlas-worktrees/atlas-auth",
                  repo: "esoteria-hq/atlas",
                  branch: "feat/auth",
                  approval_mode: "ask",
                }
              : null,
      });
    engine.seed("code-main", [["rep", "Main prompt"]], "Main thread");
    engine.seed("code-wt", [["rep", "Auth prompt"]], "Auth worktree");
    engine.seed("code-wait", [["rep", "Tests prompt"]], "Tests worktree");

    const { user } = await openSessionPage(engine);
    await switchRailMode(user, "Code");

    const atlas = await waitFor(() => {
      const repo = codeGroup().querySelector<HTMLElement>('[data-rail-repo="esoteria-hq/atlas"]');
      expect(repo).not.toBeNull();
      return repo as HTMLElement;
    });

    // Branch pill appears on non-main worktree threads and stays hidden on `main`.
    const mainBtn = within(atlas).getByRole("button", { name: "Main thread" });
    expect(mainBtn.querySelector("[data-thread-branch]")).toBeNull();

    const wtBtn = await within(atlas).findByRole("button", { name: "Auth worktree, working" });
    expect(wtBtn.querySelector('[data-thread-status="working"]')).not.toBeNull();
    expect(wtBtn.querySelector('[data-thread-branch="feat/auth"]')).toHaveTextContent("feat/auth");

    const waitBtn = within(atlas).getByRole("button", { name: "Tests worktree, waits on you" });
    expect(waitBtn.querySelector('[data-thread-status="needs-approval"]')).not.toBeNull();
    expect(waitBtn.querySelector('[data-thread-branch="fix/tests"]')).toHaveTextContent(
      "fix/tests",
    );

    // 1-click "New worktree thread" creates a worktree-backed Code session.
    await user.click(within(atlas).getByRole("button", { name: "New worktree thread in atlas" }));
    await waitFor(() =>
      expect(createdParams.at(-1)).toEqual({
        workspace_root: ATLAS,
        create_worktree: true,
      }),
    );

    // Open Main thread, then open Auth worktree in split from its row action.
    await user.click(mainBtn);
    const splitBtn = await within(atlas).findByRole("button", {
      name: "Open Auth worktree in split",
    });
    await user.click(splitBtn);
    expect(
      await screen.findByRole("region", { name: "Split thread: Auth worktree" }),
    ).toBeInTheDocument();
  });

  it("shows Teammate provenance in the Code rail and jumps back to the Teammate chat", async () => {
    const owner = { id: "tm-proto", name: "Proto Bot" };
    const { engine } = codeEngine(
      {
        "code-delegated": { workspace: ATLAS, branch: "main", teammate: owner },
      },
      [
        {
          session_id: "code-delegated",
          workspace_root: ATLAS,
          repo: "esoteria-hq/atlas",
          branch: "main",
          approval_mode: "ask",
          teammate: owner,
        },
      ],
    );
    engine.handlers["teammate.list"] = (_params, { answer }) =>
      answer({
        teammates: [
          {
            id: "tm-proto",
            name: "Proto Bot",
            label: "Engineering",
            description: "Owns coding tasks.",
            avatar_color: "ink",
            avatar_shape: "circle",
            is_primary: false,
            hidden: false,
            pinned: false,
            session_id: "tm-proto-chat",
            working: false,
            waiting_count: 0,
            routine_count: 0,
            created_at: 1,
            updated_at: 1,
          },
        ],
      });
    engine.handlers["code_session.get"] = (params, { answer }) =>
      answer({
        session:
          params.session_id === "code-delegated"
            ? {
                session_id: "code-delegated",
                workspace_root: ATLAS,
                repo: "esoteria-hq/atlas",
                branch: "main",
                approval_mode: "ask",
                teammate: owner,
              }
            : null,
      });
    engine.seed("tm-proto-chat", [["rep", "Fix the build"]], "Proto Bot");
    engine.seed("code-delegated", [["rep", "Fix the build in atlas"]], "Fix the build");
    const { user } = await openSessionPage(engine);
    await switchRailMode(user, "Code");

    const atlas = await waitFor(() => {
      const repo = codeGroup().querySelector<HTMLElement>('[data-rail-repo="esoteria-hq/atlas"]');
      expect(repo).not.toBeNull();
      return repo as HTMLElement;
    });
    const pill = atlas.querySelector<HTMLElement>("[data-rail-code-teammate]");
    expect(pill).not.toBeNull();
    expect(pill?.textContent).toBe("Proto Bot");

    await user.click(within(atlas).getByRole("button", { name: /Fix the build/ }));
    const backLink = await screen.findByRole("button", { name: "From Proto Bot" });
    expect(backLink).toHaveAttribute("data-code-teammate-link", "");

    await user.click(backLink);
    await waitFor(() => expect(document.title).toBe("Proto Bot · Team · Atlas"));
  });
});

const FILES: CodeGitFileEntry[] = [
  { path: "src/app.ts", status: "M", unstaged: true, added: 3, removed: 1 },
  { path: "src/new.ts", status: "??", untracked: true, added: 5 },
  { path: "README.md", status: "M", staged: true, added: 1, removed: 0 },
];

const DIFF = [
  "diff --git a/src/app.ts b/src/app.ts",
  "@@ -1,2 +1,4 @@",
  " const a = 1;",
  "-const b = 2;",
  "+const b = 3;",
].join("\n");

function paneEngine() {
  const actions: CodeSessionGitActionParams[] = [];
  const diffs: { path?: string | null; staged?: boolean }[] = [];
  const answer = async (method: string, params: Record<string, unknown>) => {
    if (method === "code_git.status")
      return { root: ATLAS, branch: "fix/flaky-test", ahead: 2, behind: 0, files: FILES };
    if (method === "code_git.diff") {
      diffs.push(params);
      return { root: ATLAS, diff: DIFF, added: 1, removed: 1 };
    }
    if (method === "code_git.action") {
      actions.push(params as unknown as CodeSessionGitActionParams);
      return { ok: true, action: params.action, summary: `Did ${String(params.action)}` };
    }
    throw new Error(`Unexpected ${method}`);
  };
  const client = { request: answer, once: answer } as unknown as EngineClient;
  return { client, actions, diffs };
}

const shell = (callId: string, command: string, more: Partial<ToolStep> = {}): ToolStep => ({
  kind: "tool",
  callId,
  name: "CodeShell",
  arguments: { command },
  doing: "Running a command",
  did: "Ran a command",
  state: "done",
  summary: "",
  waiting: null,
  at: null,
  infoCards: [],
  ...more,
});

function openPane(steps: ToolStep[] = [], tab: CodeWorkspaceTab = "changes") {
  const { client, actions, diffs } = paneEngine();
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const reply = { id: "r1", role: "atlas", parts: steps } as unknown as Reply;
  const stores = {
    chat: { $chat: atom({ sessionId: "code-1", messages: [reply] }) },
  } as unknown as ChatStores;
  const view = render(
    <QueryClientProvider client={queries}>
      <EngineContext value={client}>
        <ChatContext value={stores}>
          <CodeWorkspacePane sessionId="code-1" initialTab={tab} />
        </ChatContext>
      </EngineContext>
    </QueryClientProvider>,
  );
  return { actions, diffs, view, user: userEvent.setup() };
}

describe("the side pane's code workspace", () => {
  it("lists the changed files and draws the unified diff, scoped to a file on a press", async () => {
    const { diffs, user } = openPane();

    const files = await screen.findByRole("list", { name: "Changed files" });
    expect(screen.getByRole("tab", { name: /Changes/ })).toHaveTextContent("Changes3");
    expect(screen.getByText("Changes · 3")).toBeInTheDocument();
    expect(screen.getByText("Unified")).toBeInTheDocument();
    const appRow = within(files).getByRole("button", { name: "src/app.ts, M" });
    expect(appRow).toHaveAttribute("title", "src/app.ts");
    expect(within(appRow).getByText("app.ts")).toBeInTheDocument();
    expect(within(appRow).getByText("M")).toHaveClass("text-ink");
    const newRow = within(files).getByRole("button", { name: "src/new.ts, ??" });
    expect(within(newRow).getByText("??")).toHaveClass("text-done");
    expect(screen.getByText("fix/flaky-test")).toBeInTheDocument();
    expect(screen.getByText("2 ahead · 0 behind")).toBeInTheDocument();
    const diff = await screen.findByLabelText("Unified diff");
    expect(within(diff).getByText("+const b = 3;")).toHaveClass("text-done");
    expect(within(diff).getByText("-const b = 2;")).toHaveClass("text-ink");

    await user.click(appRow);
    await waitFor(() => expect(diffs.at(-1)).toMatchObject({ path: "src/app.ts", staged: false }));
    await user.click(screen.getByRole("button", { name: "Staged" }));
    await waitFor(() => expect(diffs.at(-1)).toMatchObject({ path: "src/app.ts", staged: true }));

    await user.click(screen.getByRole("button", { name: "Comment" }));
    expect(screen.getByRole("button", { name: "Send to Atlas Code" })).toBeInTheDocument();
  });

  it("stages a file, stages all, and commits through code_git.action", async () => {
    const { actions, user } = openPane();

    await user.click(await screen.findByRole("button", { name: "Stage src/app.ts" }));
    await waitFor(() =>
      expect(actions.at(-1)).toMatchObject({
        session_id: "code-1",
        action: "stage",
        paths: ["src/app.ts"],
      }),
    );
    await user.click(screen.getByRole("button", { name: "Unstage README.md" }));
    await waitFor(() =>
      expect(actions.at(-1)).toMatchObject({ action: "unstage", paths: ["README.md"] }),
    );
    await user.click(screen.getByRole("button", { name: "Stage all" }));
    await waitFor(() =>
      expect(actions.at(-1)).toMatchObject({
        action: "stage",
        paths: ["src/app.ts", "src/new.ts"],
      }),
    );

    await user.type(screen.getByRole("textbox", { name: "Commit message" }), "Fix the flaky test");
    await user.click(screen.getByRole("button", { name: "Commit" }));
    await waitFor(() =>
      expect(actions.at(-1)).toMatchObject({ action: "commit", message: "Fix the flaky test" }),
    );
    await waitFor(() =>
      expect(screen.getByRole("textbox", { name: "Commit message" })).toHaveValue(""),
    );
  });

  it("asks once more before reverting a file", async () => {
    const { actions, user } = openPane();

    await user.click(await screen.findByRole("button", { name: "Revert src/app.ts" }));
    expect(actions).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Confirm revert src/app.ts" }));
    await waitFor(() =>
      expect(actions.at(-1)).toMatchObject({ action: "revert", paths: ["src/app.ts"] }),
    );
  });

  it("shows each CodeShell command with its exit and live output on the Terminal tab", async () => {
    const { user } = openPane([
      shell("c1", "bun test", {
        output: "12 pass\n0 fail",
        detail: { kind: "shell", exit_code: 0, sandboxed: true },
      }),
      shell("c2", "bun run build", { state: "running", output: "building..." }),
    ]);

    await user.click(screen.getByRole("tab", { name: "Terminal" }));
    const commands = screen.getByRole("list", { name: "Shell commands" });
    const blocks = within(commands).getAllByRole("listitem");
    expect(blocks).toHaveLength(2);
    const [ran, running] = blocks as [HTMLElement, HTMLElement];
    expect(ran).toHaveTextContent("bun test");
    expect(within(ran).getByRole("status")).toHaveTextContent("exit 0");
    expect(within(ran).getByText("sandboxed")).toBeInTheDocument();
    expect(within(ran).getByLabelText("Output of bun test")).toHaveTextContent("12 pass");
    expect(within(running).getByRole("status")).toHaveTextContent("running");
    expect(within(running).getByLabelText("Output of bun run build")).toHaveTextContent(
      "building...",
    );
  });

  it("says where shell commands will appear before Atlas runs any", () => {
    openPane([], "terminal");
    expect(screen.getByText("Shell commands run by Atlas Code appear here.")).toBeInTheDocument();
  });

  it("renders Changes, Terminal, and Browser tabs and quick-launches a local preview", async () => {
    const { user } = openPane();
    expect(screen.getByRole("tab", { name: /Changes/ })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: "Terminal" })).toHaveAttribute("aria-selected", "false");
    expect(screen.getByRole("tab", { name: "Browser" })).toHaveAttribute("aria-selected", "false");

    await user.click(screen.getByRole("tab", { name: "Browser" }));
    expect(screen.getByRole("tab", { name: "Browser" })).toHaveAttribute("aria-selected", "true");
    expect(
      screen.getByText("Preview a local dev server here, or start one in Terminal."),
    ).toBeInTheDocument();
    expect(screen.getByText("No server connected")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "localhost:3000" }));
    const frame = screen.getByTitle("Browser preview");
    expect(frame).toHaveAttribute("src", "http://localhost:3000");
    expect(screen.getByText("localhost:3000")).toBeInTheDocument();
    expect(screen.getByText("Local preview")).toBeInTheDocument();
  });
});
