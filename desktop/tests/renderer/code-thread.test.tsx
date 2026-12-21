// Atlas Code threads: right-aligned user chat bubbles and flat code replies (thinking, grouped
// reads, inline diffs, live shell output, reviewer checks); non-code chats keep their bubbles.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard, CodeSessionView } from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { ApprovalsContext, createApprovals } from "../../src/renderer/store/approvals";
import { ChatContext } from "../../src/renderer/app/session/chat-context";
import { TASK_TOOL } from "../../src/renderer/app/session/CodeStepCards";
import { SessionMessages } from "../../src/renderer/app/session/SessionMessages";
import {
  createChat,
  type RepMessage,
  type Reply,
  type ReplyPart,
  type ToolStep,
  type TranscriptMessage,
} from "../../src/renderer/store/chat";
import { createMadeFiles } from "../../src/renderer/store/made-files";
import { createNavigator, NavigatorContext } from "../../src/renderer/store/nav";
import { createSessionList } from "../../src/renderer/store/sessions";
import { createSidePane, SidePaneContext } from "../../src/renderer/store/side-pane";
import { createUnsent } from "../../src/renderer/store/unsent";
import { EngineClient } from "../../src/shared/engine-client";
import { DEV_SERVER, fakeBridge } from "./fake-bridge";
import { FakeComputer } from "./fake-grants";
import { signIn } from "./open-main-window";

const CODE_SESSION: CodeSessionView = {
  session_id: "code-1",
  workspace_root: "/Users/dev/src/atlas",
  branch: "feat/thread",
  approval_mode: "ask",
};

const prompt = (text: string): RepMessage => ({
  id: "m1",
  role: "rep",
  text,
  messageId: 7,
  compacted: false,
  sentAt: Date.now(),
  files: [],
});

const step = (
  callId: string,
  name: string,
  args: ToolStep["arguments"],
  more: Partial<ToolStep> = {},
): ToolStep => ({
  kind: "tool",
  callId,
  name,
  arguments: args,
  doing: `Running ${name}`,
  did: `Ran ${name}`,
  state: "done",
  summary: "",
  waiting: null,
  at: null,
  infoCards: [],
  ...more,
});

const reply = (parts: ReplyPart[], more: Partial<Reply> = {}): Reply => ({
  id: "m2",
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
  ...more,
});

function renderThread(
  messages: TranscriptMessage[],
  codeSession: CodeSessionView | null,
  extra: { working?: boolean } = {},
) {
  window.atlas = fakeBridge({
    computer: new FakeComputer(),
    server: DEV_SERVER,
    checked: () => "signed-in",
  });
  const engine = new EngineClient({ address: async () => null });
  const navigator = createNavigator("home");
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const stores = {
    chat: createChat(engine),
    sessions: createSessionList(engine, { queries }),
    unsent: createUnsent(),
    madeFiles: createMadeFiles(),
  };
  const approvals = createApprovals(engine);
  const wrap = (children: ReactNode) => (
    <QueryClientProvider client={queries}>
      <EngineContext value={engine}>
        <ApprovalsContext value={approvals}>
          <NavigatorContext value={navigator}>
            <SidePaneContext value={createSidePane()}>
              <ChatContext value={stores}>{children}</ChatContext>
            </SidePaneContext>
          </NavigatorContext>
        </ApprovalsContext>
      </EngineContext>
    </QueryClientProvider>
  );
  const draw = (shown: TranscriptMessage[], opts: { working?: boolean } = extra) =>
    wrap(
      <SessionMessages
        sessionId="s1"
        messages={shown}
        opening={false}
        canAct
        onEdit={() => true}
        onAskAgain={() => undefined}
        onRate={() => undefined}
        working={opts.working ?? false}
        codeSession={codeSession}
      />,
    );
  const view = render(draw(messages));
  return {
    ...view,
    engine,
    navigator,
    redraw: (shown: TranscriptMessage[], opts?: { working?: boolean }) =>
      view.rerender(draw(shown, opts ?? extra)),
  };
}

const log = () => screen.getByRole("log", { name: "Messages" });
function one<T extends HTMLElement>(selector: string): T {
  const found = log().querySelector<T>(selector);
  if (!found) throw new Error(`Nothing matches ${selector}`);
  return found;
}
function at<T>(list: ArrayLike<T>, index: number): T {
  const found = list[index];
  if (found === undefined) throw new Error(`Nothing at ${index}`);
  return found;
}

describe("an Atlas Code thread", () => {
  afterEach(() => {
    signIn.verdict = "signed-in";
  });

  it("draws the prompt as a right-aligned user chat bubble", () => {
    renderThread([prompt("Fix the flaky login test")], CODE_SESSION);

    const article = one<HTMLElement>('article[data-role="rep"]');
    expect(article).not.toHaveAttribute("data-code-prompt");
    expect(article.className).toContain("self-end");
    expect(article.querySelector('[class*="bg-bubble-user"]')).toHaveTextContent(
      "Fix the flaky login test",
    );
    expect(within(article).queryByText("atlas · feat/thread")).toBeNull();
    expect(within(article).getByRole("button", { name: "Edit message" })).toBeInTheDocument();
  });

  it("draws a mid-turn correction as a right-aligned user chat bubble", () => {
    renderThread(
      [
        prompt("Fix the flaky login test"),
        reply([
          {
            kind: "correction",
            id: "corr-1",
            messageId: 2,
            text: "Also check the logout test",
            problem: null,
          },
        ]),
      ],
      CODE_SESSION,
    );

    const correction = one<HTMLElement>("[data-code-correction]");
    expect(correction.className).toContain("self-end");
    expect(correction.querySelector('[class*="bg-bubble-user"]')).toHaveTextContent(
      "Also check the logout test",
    );
    expect(within(correction).queryByText("You added")).toBeNull();
  });

  it("folds finished thinking to one line that opens on each step's detail", () => {
    renderThread(
      [
        prompt("Why does it fail?"),
        reply([{ kind: "text", text: "Found it." }], {
          thoughtDetails: [
            { text: "Reading the test", detail: "The test **waits** on a timer." },
            { text: "Checking the fixture" },
          ],
        }),
      ],
      CODE_SESSION,
    );

    const thinking = one<HTMLDetailsElement>("[data-code-thinking]");
    expect(thinking.open).toBe(false);
    expect(within(thinking).getByText(/Thought/)).toHaveTextContent("Thought · 2 steps");
    expect(within(thinking).getByText("waits").tagName).toBe("STRONG");
    expect(within(thinking).getByText("Checking the fixture")).toBeInTheDocument();
  });

  it("keeps thinking open while the reply actively streams", () => {
    renderThread(
      [prompt("Go"), reply([], { status: "streaming", thought: "Planning the fix" })],
      CODE_SESSION,
      { working: true },
    );

    const thinking = one<HTMLDetailsElement>("[data-code-thinking]");
    expect(thinking.open).toBe(true);
    expect(thinking).toHaveTextContent("Thinking…");
    expect(thinking).toHaveTextContent("Planning the fix");
  });

  it("collapses thinking to Thought when a streaming turn pauses on an approval card or stops working", async () => {
    const user = userEvent.setup();
    const pendingCard: ApprovalCard = {
      id: "card-1",
      session_id: "s1",
      place: "chat",
      kind: "tool.action",
      account: "the user's computer",
      summary: "Run pytest",
      status: "pending",
      lifecycle: { status: "pending" },
      edited: false,
      body: {
        kind: "tool.action",
        tool_action: {
          app: "Atlas Code",
          lines: [{ label: "Command", value: "pytest" }],
        },
      },
      category: "answer",
      proposed_at: 1_700_000_000,
      click_only: false,
      yes_word: "Run",
      state_revision: 1,
    };
    const thoughtDetails = [{ text: "Inspecting the repo" }, { text: "Preparing the test run" }];

    const { redraw } = renderThread(
      [prompt("Run tests"), reply([], { status: "streaming", thoughtDetails })],
      CODE_SESSION,
      { working: true },
    );

    let thinking = one<HTMLDetailsElement>("[data-code-thinking]");
    expect(thinking.open).toBe(true);
    expect(thinking).toHaveTextContent("Thinking…");

    // Turn yields on a pending approval card while reply.status is still "streaming".
    redraw(
      [
        prompt("Run tests"),
        reply([{ kind: "approval", card: pendingCard, deciding: false, problem: null }], {
          status: "streaming",
          thoughtDetails,
        }),
      ],
      { working: true },
    );

    thinking = one<HTMLDetailsElement>("[data-code-thinking]");
    expect(thinking.open).toBe(false);
    expect(thinking).not.toHaveTextContent("Thinking…");
    expect(within(thinking).getByText(/Thought/)).toHaveTextContent("Thought · 2 steps");

    // User can still expand collapsed thoughts manually.
    await user.click(thinking.querySelector("summary") as HTMLElement);
    expect(thinking.open).toBe(true);

    // Turn also collapses when working becomes false while reply.status stays "streaming".
    redraw([prompt("Run tests"), reply([], { status: "streaming", thoughtDetails })], {
      working: true,
    });
    expect(one<HTMLDetailsElement>("[data-code-thinking]").open).toBe(true);

    redraw([prompt("Run tests"), reply([], { status: "streaming", thoughtDetails })], {
      working: false,
    });
    thinking = one<HTMLDetailsElement>("[data-code-thinking]");
    expect(thinking.open).toBe(false);
    expect(within(thinking).getByText(/Thought/)).toHaveTextContent("Thought · 2 steps");
  });

  it("groups reads and searches in a row on one line, then the edit as an inline diff", () => {
    renderThread(
      [
        prompt("Rename the helper"),
        reply([
          step(
            "r1",
            "CodeRead",
            { path: "src/a.ts" },
            { detail: { kind: "read", path: "src/a.ts" } },
          ),
          step(
            "r2",
            "CodeRead",
            { path: "src/b.ts" },
            { detail: { kind: "read", path: "src/b.ts" } },
          ),
          step(
            "g1",
            "CodeGrep",
            { pattern: "oldName" },
            { detail: { kind: "search", match_count: 4, spilled_path: "/tmp/grep.txt" } },
          ),
          step(
            "e1",
            "CodeEdit",
            { path: "src/a.ts" },
            {
              detail: {
                kind: "edit",
                path: "src/a.ts",
                added: 1,
                removed: 1,
                diff: "@@ -1,2 +1,2 @@\n-export const oldName = 1;\n+export const newName = 1;\n context();",
              },
            },
          ),
          step("r3", "CodeRead", { path: "src/c.ts" }),
        ]),
      ],
      CODE_SESSION,
    );

    const groups = log().querySelectorAll<HTMLDetailsElement>("[data-code-reads]");
    expect(groups).toHaveLength(2);
    const first = at(groups, 0);
    expect(first.querySelector("summary")).toHaveTextContent("Read 2 files · 1 search");
    expect(within(first).getAllByText("a.ts").length).toBeGreaterThan(0);
    expect(within(first).getAllByText("oldName", { selector: "code" })).toHaveLength(2);
    expect(within(first).getByText("4 matches")).toBeInTheDocument();
    expect(within(first).getByText("/tmp/grep.txt")).toBeInTheDocument();
    expect(at(groups, 1).querySelector("summary")).toHaveTextContent("Read 1 file");

    const diff = one<HTMLDetailsElement>("[data-code-diff]");
    expect(diff.open).toBe(false);
    expect(diff.querySelector("summary")).toHaveTextContent("src/a.ts+1 -1");
    const lines = within(diff).getByLabelText("Changes to src/a.ts");
    expect(within(lines).getByText("+export const newName = 1;")).toHaveClass("text-done");
    expect(within(lines).getByText("-export const oldName = 1;")).toHaveClass("text-ink");
    expect(within(lines).getByText("@@ -1,2 +1,2 @@")).toHaveClass("text-ink-3");
    // Steps follow each other in the order they ran.
    const order = [...log().querySelectorAll("[data-code-reads], [data-code-diff]")];
    expect(order.map((node) => (node.hasAttribute("data-code-diff") ? "diff" : "reads"))).toEqual([
      "reads",
      "diff",
      "reads",
    ]);
  });

  it("marks a new file on its diff", () => {
    renderThread(
      [
        prompt("Add a readme"),
        reply([
          step(
            "w1",
            "CodeWrite",
            { path: "README.md" },
            {
              detail: {
                kind: "write",
                path: "README.md",
                created: true,
                added: 2,
                diff: "+# Hi\n+there",
              },
            },
          ),
        ]),
      ],
      CODE_SESSION,
    );

    const diff = one<HTMLElement>("[data-code-diff]");
    expect(within(diff).getByText("new")).toBeInTheDocument();
    expect(diff.querySelector("summary")).toHaveTextContent("+2 -0");
  });

  it("streams a shell step's output live, then shows its exit code and full output", () => {
    const running = step(
      "s1",
      "CodeShell",
      { command: "bun test" },
      { state: "running", output: "1 pass\n" },
    );
    const { redraw } = renderThread(
      [prompt("Run the tests"), reply([running], { status: "streaming" })],
      CODE_SESSION,
    );

    let shell = one<HTMLDetailsElement>("[data-code-shell]");
    expect(shell.open).toBe(true);
    expect(shell.querySelector("summary")).toHaveTextContent("bun test");
    expect(within(shell).getByRole("status")).toHaveTextContent("running");
    expect(within(shell).getByLabelText("Shell output")).toHaveTextContent("1 pass");

    redraw([
      prompt("Run the tests"),
      reply([{ ...running, output: "1 pass\n2 pass\n" }], { status: "streaming" }),
    ]);
    shell = one<HTMLDetailsElement>("[data-code-shell]");
    expect(shell.open).toBe(true);
    expect(within(shell).getByLabelText("Shell output")).toHaveTextContent("1 pass 2 pass");

    redraw([
      prompt("Run the tests"),
      reply([
        {
          ...running,
          state: "failed",
          detail: {
            kind: "shell",
            output: "1 pass\n2 pass\n1 fail\n",
            exit_code: 1,
            sandboxed: true,
            spilled_path: "/tmp/out.txt",
          },
        },
      ]),
    ]);
    shell = one<HTMLDetailsElement>("[data-code-shell]");
    expect(shell.open).toBe(false);
    expect(within(shell).getByRole("status")).toHaveTextContent("exit 1");
    expect(within(shell).getByText("sandboxed")).toBeInTheDocument();
    expect(within(shell).getByLabelText("Shell output")).toHaveTextContent("1 fail");
    expect(within(shell).getByText("/tmp/out.txt")).toBeInTheDocument();
  });

  it("groups consecutive finished scripts into one quiet line and shows Worked for duration", () => {
    renderThread(
      [
        prompt("Check release notes"),
        reply([
          step(
            "sc1",
            "CodeScript",
            { code: "print(1)" },
            { at: 1_700_000_000, detail: { kind: "script", tool_calls: 2, output: "a" } },
          ),
          step(
            "sc2",
            "CodeScript",
            { code: "print(2)" },
            { at: 1_700_000_042, detail: { kind: "script", tool_calls: 3, output: "b" } },
          ),
          { kind: "text", text: "Release 0.1.19 is ready." },
        ]),
      ],
      CODE_SESSION,
    );

    expect(one<HTMLElement>("[data-code-worked]")).toHaveTextContent("Worked for 42s");
    const group = one<HTMLDetailsElement>("[data-code-scripts]");
    expect(group.open).toBe(false);
    expect(group.querySelector("summary")).toHaveTextContent("Ran 2 scripts · 5 calls");
    expect(group.querySelectorAll("[data-code-script]")).toHaveLength(2);
  });

  it("sets the reviewer's check apart with its model, effort, phase, and review", () => {
    renderThread(
      [
        prompt("Review it"),
        reply([
          step(
            "a1",
            "CodeAdvisor",
            {},
            {
              detail: {
                kind: "advisor",
                advisor_model: "claude-opus-5-5",
                advisor_effort: "max",
                advisor_phase: "verify",
                output: "Looks right. **Add a test** for the empty case.",
              },
            },
          ),
          step("t1", "TodoWrite", {}, { did: "Updated the plan", summary: "3 items" }),
        ]),
      ],
      CODE_SESSION,
    );

    const advisor = screen.getByRole("region", { name: "Reviewer" });
    expect(advisor).toHaveTextContent("claude-opus-5-5");
    expect(advisor).toHaveTextContent("max");
    expect(advisor).toHaveTextContent("Final verification");
    expect(within(advisor).getByText("Add a test").tagName).toBe("STRONG");
    expect(log().querySelector("[data-code-step]")).toHaveTextContent("Updated the plan· 3 items");
  });

  it("writes Atlas's words as full-width Markdown prose, not in a bubble", () => {
    renderThread(
      [
        prompt("Summarize"),
        reply([
          { kind: "text", text: "The fix is **done**." },
          {
            kind: "message",
            callId: "c1",
            type: "text",
            content: "Sent: all `3` tests pass.",
            images: [],
            attachment: null,
            voiceMemo: false,
            codingJobs: [],
          },
        ]),
      ],
      CODE_SESSION,
    );

    const article = one<HTMLElement>('article[data-role="atlas"]');
    expect(article).toHaveAttribute("data-code-reply");
    const prose = article.querySelectorAll("[data-code-prose]");
    expect(prose).toHaveLength(2);
    expect(within(prose[0] as HTMLElement).getByText("done").tagName).toBe("STRONG");
    expect(within(prose[1] as HTMLElement).getByText("3").tagName).toBe("CODE");
    expect(article.querySelectorAll('[class*="bg-bubble-atlas"]')).toHaveLength(0);
    expect(within(article).getByRole("button", { name: "Copy" })).toBeInTheDocument();
  });

  it("renders an isolated-worktree Task card and opens a new session in that worktree", async () => {
    const user = userEvent.setup();
    const { engine, navigator } = renderThread(
      [
        prompt("Run a subagent in a worktree"),
        reply([
          step(
            "wt-1",
            TASK_TOOL,
            { description: "Fallback desc", isolated_worktree: true },
            {
              detail: {
                kind: "task",
                description: "Refactor retry loop",
                worktree_path: "/Users/dev/src/atlas/.worktrees/retry-loop",
                worktree_branch: "atlas/retry-loop",
                worktree_changed: true,
                worktree_cleaned: false,
                worktree_summary: "Updated backoff helper and added unit tests.",
              },
            },
          ),
        ]),
      ],
      CODE_SESSION,
    );

    const created: Array<{ method: string; params: Record<string, unknown> }> = [];
    vi.spyOn(engine, "once").mockImplementation(((
      method: string,
      params: Record<string, unknown>,
    ) => {
      created.push({ method, params });
      return Promise.resolve({
        session: {
          session_id: "code-wt-opened",
          workspace_root: params.workspace_root,
          branch: "atlas/retry-loop",
          approval_mode: "ask",
        },
        epoch: "fake-epoch",
      });
    }) as never);

    const card = one<HTMLElement>("[data-code-worktree-task]");
    expect(card).toHaveAccessibleName("Isolated worktree task");
    expect(within(card).getByText("Refactor retry loop")).toBeInTheDocument();
    expect(within(card).getByText("atlas/retry-loop")).toBeInTheDocument();
    expect(within(card).getByRole("status")).toHaveTextContent("modified");
    expect(
      within(card).getByText("Updated backoff helper and added unit tests."),
    ).toBeInTheDocument();

    const openBtn = within(card).getByRole("button", { name: "Open worktree" });
    expect(openBtn).toBeEnabled();
    await user.click(openBtn);

    await waitFor(() => {
      expect(created).toEqual([
        {
          method: "code_session.create",
          params: { workspace_root: "/Users/dev/src/atlas/.worktrees/retry-loop" },
        },
      ]);
      expect(navigator.$nav.get()).toMatchObject({ section: "session", id: "code-wt-opened" });
    });
  });

  it("shows cleaned up and hides Open worktree for a cleaned isolated-worktree Task", () => {
    renderThread(
      [
        prompt("Check formatting in a worktree"),
        reply([
          step(
            "wt-2",
            TASK_TOOL,
            { description: "Check formatting", isolated_worktree: true },
            {
              detail: {
                kind: "task",
                description: "Check formatting",
                worktree_path: "/Users/dev/src/atlas/.worktrees/check-fmt",
                worktree_branch: "atlas/check-fmt",
                worktree_changed: false,
                worktree_cleaned: true,
                worktree_summary: "No files changed; worktree removed.",
              },
            },
          ),
        ]),
      ],
      CODE_SESSION,
    );

    const card = one<HTMLElement>("[data-code-worktree-task]");
    expect(within(card).getByText("Check formatting")).toBeInTheDocument();
    expect(within(card).getByRole("status")).toHaveTextContent("cleaned up");
    expect(within(card).queryByRole("button", { name: "Open worktree" })).toBeNull();
  });

  it("keeps a regular non-worktree Task as a generic step line", () => {
    renderThread(
      [
        prompt("Inspect the logs"),
        reply([
          step(
            "t-plain",
            TASK_TOOL,
            { description: "Inspect logs" },
            { did: "Ran subagent", summary: "Found 2 warnings" },
          ),
        ]),
      ],
      CODE_SESSION,
    );

    expect(log().querySelector("[data-code-worktree-task]")).toBeNull();
    expect(one<HTMLElement>("[data-code-step]")).toHaveTextContent(
      "Ran subagent· Found 2 warnings",
    );
  });

  it("keeps Copy, Reply, and Ask it again on Code replies and omits thumbs up/down buttons", () => {
    renderThread(
      [prompt("Fix the test"), reply([{ kind: "text", text: "Fixed the flaky timer." }])],
      CODE_SESSION,
    );

    const article = one<HTMLElement>("[data-code-reply]");
    expect(within(article).getByRole("button", { name: "Copy" })).toBeInTheDocument();
    expect(within(article).getByRole("button", { name: "Ask it again" })).toBeInTheDocument();
    expect(within(article).queryByRole("button", { name: "Good answer" })).toBeNull();
    expect(within(article).queryByRole("button", { name: "Bad answer" })).toBeNull();
  });
});

describe("a chat that is not Atlas Code", () => {
  it("keeps the user's and Atlas's bubbles", () => {
    renderThread(
      [
        prompt("How is Acme doing?"),
        reply([
          step("s1", "CodeShell", { command: "ls" }, { output: "a.txt" }),
          {
            kind: "message",
            callId: "c1",
            type: "text",
            content: "Acme renews in March.",
            images: [],
            attachment: null,
            voiceMemo: false,
            codingJobs: [],
          },
        ]),
      ],
      null,
    );

    expect(log().querySelector("[data-code-reply], [data-code-shell]")).toBeNull();
    expect(log().querySelector('[class*="bg-bubble-user"]')).toHaveTextContent(
      "How is Acme doing?",
    );
    expect(log().querySelector('[data-message="atlas"]')).toHaveTextContent(
      "Acme renews in March.",
    );
  });
});
