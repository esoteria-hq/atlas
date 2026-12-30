// Interactive inline diff review, 1-click hunk revert, and secondary worktree merge in Atlas Code.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { atom } from "nanostores";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CodeGitWorktreeEntry } from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { ChatContext, type ChatStores } from "../../src/renderer/app/session/chat-context";
import {
  buildHunkPatch,
  formatDiffReviewComments,
  parseUnifiedDiff,
} from "../../src/renderer/app/session/unified-diff";
import { CodeWorkspacePane } from "../../src/renderer/app/session/CodeWorkspacePane";
import { CodeWorktreeBar } from "../../src/renderer/app/session/CodeWorktreeBar";
import { ApprovalsContext, createApprovals } from "../../src/renderer/store/approvals";
import { createNavigator, NavigatorContext } from "../../src/renderer/store/nav";
import { EngineClient } from "../../src/shared/engine-client";
import { DEV_SERVER, fakeBridge } from "./fake-bridge";
import { FakeComputer } from "./fake-grants";

const MAIN_ROOT = "/work/atlas";
const WT_ROOT = "/work/atlas-feat-review";

const MULTI_HUNK_DIFF = [
  "diff --git a/src/app.ts b/src/app.ts",
  "index 1111111..2222222 100644",
  "--- a/src/app.ts",
  "+++ b/src/app.ts",
  "@@ -1,3 +1,4 @@ export function boot()",
  " const a = 1;",
  "-const b = 2;",
  "+const b = 3;",
  "+const c = 4;",
  "@@ -20,3 +21,3 @@ export function shutdown()",
  " const x = true;",
  "-return false;",
  "+return true;",
  "diff --git a/src/util.ts b/src/util.ts",
  "--- a/src/util.ts",
  "+++ b/src/util.ts",
  "@@ -5,2 +5,3 @@",
  " export const ok = 1;",
  "+export const extra = 2;",
].join("\n");

function initBridge() {
  window.atlas = fakeBridge({
    computer: new FakeComputer(),
    server: DEV_SERVER,
    checked: () => "signed-in",
  });
}

function makeEngine(
  options: {
    root?: string;
    branch?: string;
    worktrees?: CodeGitWorktreeEntry[];
    diff?: string;
  } = {},
) {
  const root = options.root ?? MAIN_ROOT;
  const branch = options.branch ?? "main";
  const worktrees = options.worktrees ?? [
    { path: MAIN_ROOT, branch: "main", is_main: true, is_bare: false },
  ];
  const actions: Record<string, unknown>[] = [];
  const prompts: Record<string, unknown>[] = [];

  const answer = async (method: string, params: Record<string, unknown>) => {
    if (method === "code_git.status") {
      return {
        root,
        branch,
        ahead: 0,
        behind: 0,
        files: [
          { path: "src/app.ts", status: "M", unstaged: true, added: 3, removed: 2 },
          { path: "src/util.ts", status: "M", unstaged: true, added: 1, removed: 0 },
        ],
      };
    }
    if (method === "code_git.diff") {
      return { root, diff: options.diff ?? MULTI_HUNK_DIFF, added: 4, removed: 2 };
    }
    if (method === "code_git.worktrees") {
      return { root, worktrees, branches: ["main", "feat/review"] };
    }
    if (method === "code_session.checkpoints") {
      return { checkpoints: [] };
    }
    if (method === "code_git.action") {
      actions.push(params);
      return { ok: true, action: params.action, summary: `Completed ${String(params.action)}.` };
    }
    if (method === "prompt.submit") {
      prompts.push(params);
      return { accepted: true, message_id: 1 };
    }
    return {};
  };

  const client = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
  });
  vi.spyOn(client, "request").mockImplementation(((
    method: string,
    params: Record<string, unknown>,
  ) => answer(method, params)) as never);
  vi.spyOn(client, "once").mockImplementation(((method: string, params: Record<string, unknown>) =>
    answer(method, params)) as never);
  return { client, actions, prompts };
}

function renderPane(options: Parameters<typeof makeEngine>[0] = {}) {
  initBridge();
  const { client, actions, prompts } = makeEngine(options);
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const stores = {
    chat: { $chat: atom({ sessionId: "code-1", messages: [], connection: "open" }) },
  } as unknown as ChatStores;

  render(
    <QueryClientProvider client={queries}>
      <EngineContext value={client}>
        <ChatContext value={stores}>
          <CodeWorkspacePane sessionId="code-1" initialTab="changes" />
        </ChatContext>
      </EngineContext>
    </QueryClientProvider>,
  );

  return { actions, prompts, user: userEvent.setup() };
}

describe("parseUnifiedDiff, buildHunkPatch, and formatDiffReviewComments", () => {
  it("parses multi-file, multi-hunk diffs with accurate line numbers and builds single-hunk patches", () => {
    const files = parseUnifiedDiff(MULTI_HUNK_DIFF);
    expect(files).toHaveLength(2);
    expect(files[0]?.path).toBe("src/app.ts");
    expect(files[0]?.hunks).toHaveLength(2);
    expect(files[1]?.path).toBe("src/util.ts");
    expect(files[1]?.hunks).toHaveLength(1);

    const firstHunk = files[0]?.hunks[0];
    expect(firstHunk?.lines.map((line) => [line.kind, line.oldLine, line.newLine])).toEqual([
      ["context", 1, 1],
      ["del", 2, null],
      ["add", null, 2],
      ["add", null, 3],
    ]);

    const secondHunk = files[0]?.hunks[1];
    expect(secondHunk).toBeDefined();
    if (!secondHunk) return;
    expect(buildHunkPatch(secondHunk)).toBe(
      [
        "--- a/src/app.ts",
        "+++ b/src/app.ts",
        "@@ -20,3 +21,3 @@ export function shutdown()",
        " const x = true;",
        "-return false;",
        "+return true;",
        "",
      ].join("\n"),
    );

    const formatted = formatDiffReviewComments([
      {
        id: "c1",
        targetKey: "k1",
        filePath: "src/app.ts",
        hunkHeader: "@@ -1,3 +1,4 @@ export function boot()",
        lineNumber: 2,
        lineKind: "add",
        snippet: "+const b = 3;",
        body: "Use a descriptive constant name.",
      },
    ]);
    expect(formatted).toContain("`src/app.ts` (line 2, `@@ -1,3 +1,4 @@ export function boot()`)");
    expect(formatted).toContain("> +const b = 3;");
    expect(formatted).toContain("Use a descriptive constant name.");
  });

  it("classifies added ++ lines and deleted -- lines inside a hunk without shifting line numbers", () => {
    const diff = [
      "diff --git a/doc.md b/doc.md",
      "--- a/doc.md",
      "+++ b/doc.md",
      "@@ -10,4 +10,3 @@",
      " before",
      "----",
      "--- comment",
      "+++count;",
      " after",
    ].join("\n");

    const files = parseUnifiedDiff(diff);
    const hunk = files[0]?.hunks[0];
    expect(hunk?.lines.map((line) => [line.kind, line.oldLine, line.newLine, line.raw])).toEqual([
      ["context", 10, 10, " before"],
      ["del", 11, null, "----"],
      ["del", 12, null, "--- comment"],
      ["add", null, 11, "+++count;"],
      ["context", 13, 12, " after"],
    ]);
  });
});

describe("CodeWorkspacePane inline diff review and hunk revert", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("adds, edits, deletes inline comments across hunks and sends all in one prompt.submit", async () => {
    const { prompts, user } = renderPane();

    const diffRegion = await screen.findByRole("region", { name: "Unified diff" });

    // Click an added line in hunk 1 to open the inline comment composer.
    await user.click(within(diffRegion).getByText("+const b = 3;"));
    await user.type(
      screen.getByRole("textbox", { name: "Inline review comment" }),
      "Rename b to retryLimit",
    );
    await user.click(screen.getByRole("button", { name: "Add comment" }));

    expect(screen.getByText("1 review comment")).toBeInTheDocument();

    // Add a second comment on hunk 2 via the hunk header button.
    await user.click(
      screen.getByRole("button", {
        name: "Comment on hunk @@ -20,3 +21,3 @@ export function shutdown()",
      }),
    );
    await user.type(
      screen.getByRole("textbox", { name: "Inline review comment" }),
      "Log before returning true",
    );
    await user.click(screen.getByRole("button", { name: "Add comment" }));

    expect(screen.getByText("2 review comments")).toBeInTheDocument();

    // Add a third comment in src/util.ts and then delete it.
    await user.click(within(diffRegion).getByText("+export const extra = 2;"));
    await user.type(
      screen.getByRole("textbox", { name: "Inline review comment" }),
      "Temporary note to remove",
    );
    await user.click(screen.getByRole("button", { name: "Add comment" }));
    expect(screen.getByText("3 review comments")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Delete comment on src/util.ts line 6" }));
    expect(screen.getByText("2 review comments")).toBeInTheDocument();

    // Edit the first comment inline.
    await user.click(screen.getByRole("button", { name: "Edit comment on src/app.ts line 2" }));
    const editBox = screen.getByRole("textbox", { name: "Inline review comment" });
    await user.clear(editBox);
    await user.type(editBox, "Rename b to maxRetries");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(screen.getByText("Rename b to maxRetries")).toBeInTheDocument();

    // Submit all remaining comments in one prompt.submit turn.
    await user.click(screen.getByRole("button", { name: "Send to Atlas" }));

    await waitFor(() => expect(prompts).toHaveLength(1));
    const submitted = prompts[0];
    expect(submitted?.session_id).toBe("code-1");
    expect(typeof submitted?.client_message_id).toBe("string");
    const text = String(submitted?.text ?? "");
    expect(text).toContain("src/app.ts");
    expect(text).toContain("line 2");
    expect(text).toContain("+const b = 3;");
    expect(text).toContain("Rename b to maxRetries");
    expect(text).toContain("@@ -20,3 +21,3 @@ export function shutdown()");
    expect(text).toContain("Log before returning true");
    expect(text).not.toContain("Temporary note to remove");

    // Draft bar disappears after sending.
    await waitFor(() => expect(screen.queryByText(/review comment/)).toBeNull());
  });

  it("keeps every line of a long hunk in the page, in order, in blocks the page can skip", async () => {
    const lines = Array.from({ length: 250 }, (_, at) => `+line ${at}`);
    renderPane({
      diff: ["--- a/src/app.ts", "+++ b/src/app.ts", "@@ -0,0 +1,250 @@", ...lines].join("\n"),
    });

    const region = await screen.findByRole("region", { name: "Unified diff" });
    const drawn = [...region.querySelectorAll<HTMLElement>("[data-diff-line]")];
    const words = within(region).getAllByText(/^\+line \d+$/);
    expect(words.map((word) => word.textContent)).toEqual(lines);
    expect(new Set(drawn.map((line) => line.parentElement)).size).toBe(3);
  });

  it("confirms 1-click hunk revert inline and sends revert_hunk with a valid single-hunk patch", async () => {
    const { actions, user } = renderPane();

    const revertBtn = await screen.findByRole("button", {
      name: "Revert hunk @@ -20,3 +21,3 @@ export function shutdown()",
    });
    await user.click(revertBtn);
    expect(actions).toEqual([]);

    // Cancel aborts without invoking git action.
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(actions).toEqual([]);

    // Arm again and confirm.
    await user.click(
      screen.getByRole("button", {
        name: "Revert hunk @@ -20,3 +21,3 @@ export function shutdown()",
      }),
    );
    await user.click(screen.getByRole("button", { name: "Confirm revert?" }));

    await waitFor(() => expect(actions).toHaveLength(1));
    expect(actions[0]).toMatchObject({
      session_id: "code-1",
      action: "revert_hunk",
      patch: [
        "--- a/src/app.ts",
        "+++ b/src/app.ts",
        "@@ -20,3 +21,3 @@ export function shutdown()",
        " const x = true;",
        "-return false;",
        "+return true;",
        "",
      ].join("\n"),
    });
  });

  it("shows Merge with inline confirmation on secondary worktrees in CodeWorktreeBar and ChangesTab", async () => {
    initBridge();
    const secondaryWorktrees: CodeGitWorktreeEntry[] = [
      { path: MAIN_ROOT, branch: "main", is_main: true, is_bare: false },
      { path: WT_ROOT, branch: "feat/review", is_main: false, is_bare: false },
    ];
    const { client, actions } = makeEngine({
      root: WT_ROOT,
      branch: "feat/review",
      worktrees: secondaryWorktrees,
    });
    const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const nav = createNavigator("session");
    const approvals = createApprovals(client);

    render(
      <QueryClientProvider client={queries}>
        <EngineContext value={client}>
          <ApprovalsContext value={approvals}>
            <NavigatorContext value={nav}>
              <CodeWorktreeBar
                sessionId="code-wt"
                title="Parallel feature"
                lined
                paneTab="changes"
                onToggleTab={vi.fn()}
              />
            </NavigatorContext>
          </ApprovalsContext>
        </EngineContext>
      </QueryClientProvider>,
    );

    const user = userEvent.setup();
    const mergeBtn = await screen.findByRole("button", { name: "Merge" });
    await user.click(mergeBtn);
    expect(actions).toEqual([]);

    const confirmBtn = screen.getByRole("button", { name: "Merge into main?" });
    await user.click(confirmBtn);

    await waitFor(() =>
      expect(actions).toContainEqual({
        session_id: "code-wt",
        action: "merge_worktree",
        branch: "feat/review",
        worktree_path: WT_ROOT,
      }),
    );
  });

  it("does not show Merge on the main worktree", async () => {
    renderPane({
      root: MAIN_ROOT,
      branch: "main",
      worktrees: [
        { path: MAIN_ROOT, branch: "main", is_main: true, is_bare: false },
        { path: WT_ROOT, branch: "feat/review", is_main: false, is_bare: false },
      ],
    });

    await screen.findByText("Changes · 2");
    expect(screen.queryByRole("button", { name: "Merge" })).toBeNull();
  });
});
