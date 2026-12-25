// Code Mode UI: CodeScriptCard in bubble-free Atlas Code replies, CodeSkill grouping,
// and repo-local hierarchical coding skills in `/skill` autocomplete.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CodeSessionView, RpcMethod, SkillView } from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { ChatContext } from "../../src/renderer/app/session/chat-context";
import { CodeReplyView } from "../../src/renderer/app/session/CodeReplyView";
import { Composer } from "../../src/renderer/app/session/Composer";
import {
  createChat,
  type Reply,
  type ReplyPart,
  type ToolStep,
} from "../../src/renderer/store/chat";
import { createMadeFiles } from "../../src/renderer/store/made-files";
import { createNavigator, NavigatorContext } from "../../src/renderer/store/nav";
import { createSessionList } from "../../src/renderer/store/sessions";
import { createSidePane, SidePaneContext } from "../../src/renderer/store/side-pane";
import { IDLE } from "../../src/renderer/store/turns";
import { createUnsent } from "../../src/renderer/store/unsent";
import { EngineClient } from "../../src/shared/engine-client";
import { DEV_SERVER, fakeBridge } from "./fake-bridge";
import { FakeComputer } from "./fake-grants";
import { signIn } from "./open-main-window";

const CODE_SESSION: CodeSessionView = {
  session_id: "code-1",
  workspace_root: "/work/atlas",
  branch: "feat/code-mode",
  approval_mode: "ask",
  repo: "atlas",
};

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

function renderReply(target: Reply) {
  window.atlas = fakeBridge({
    computer: new FakeComputer(),
    server: DEV_SERVER,
    checked: () => "signed-in",
  });
  const engine = new EngineClient({ address: async () => null });
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const stores = {
    chat: createChat(engine),
    sessions: createSessionList(engine, { queries }),
    unsent: createUnsent(),
    madeFiles: createMadeFiles(),
  };
  return render(
    <QueryClientProvider client={queries}>
      <EngineContext value={engine}>
        <NavigatorContext value={createNavigator("home")}>
          <SidePaneContext value={createSidePane()}>
            <ChatContext value={stores}>
              <CodeReplyView reply={target} newest rating={null} askAgain={null} />
            </ChatContext>
          </SidePaneContext>
        </NavigatorContext>
      </EngineContext>
    </QueryClientProvider>,
  );
}

const PROFILE_SKILLS: SkillView[] = [
  {
    id: "review",
    name: "Code Review",
    description: "Profile code review skill",
    origin: "builtin",
    version: "1.0.0",
    enabled: true,
    problem: null,
  },
  {
    id: "refactor",
    name: "Refactor",
    description: "Clean up code structure",
    origin: "builtin",
    version: "1.0.0",
    enabled: true,
    problem: null,
  },
];

function startComposer() {
  window.atlas = fakeBridge({
    computer: new FakeComputer(),
    server: DEV_SERVER,
    checked: () => "signed-in",
  });
  const client = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
  });
  const reads: { method: string; params: unknown }[] = [];
  vi.spyOn(client, "request").mockImplementation(((method: RpcMethod, params: unknown) => {
    reads.push({ method, params });
    if (method === "model_key.get") return Promise.resolve({ model: "claude-sonnet" });
    if (method === "code_git.status")
      return Promise.resolve({ root: "/work/atlas", branch: "feat/code-mode", files: [] });
    if (method === "code_git.worktrees")
      return Promise.resolve({
        root: "/work/atlas",
        worktrees: [],
        branches: ["feat/code-mode"],
      });
    if (method === "skill.list") return Promise.resolve({ skills: PROFILE_SKILLS });
    if (method === "code_session.skills") {
      return Promise.resolve({
        categories: [
          { name: "formal", count: 1, summary: "Formal verification" },
          { name: "quality", count: 1, summary: "Review playbooks" },
        ],
        skills: [
          {
            name: "tla-plus",
            category: "formal",
            description: "TLA+ verification workflow",
            path: ".atlas/skills/formal/tla-plus/SKILL.md",
          },
          {
            name: "review",
            category: "quality",
            description: "Repo-specific review checklist",
            path: ".atlas/skills/quality/review/SKILL.md",
          },
        ],
      });
    }
    if (method === "connector.list") return Promise.resolve({ connectors: [] });
    return Promise.reject(new Error(`unmocked ${method}`));
  }) as never);

  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queries}>
      <EngineContext value={client}>{children}</EngineContext>
    </QueryClientProvider>
  );
  const unsent = createUnsent();
  const onSend = vi.fn(() => true);
  render(
    <Composer
      sessionId="code-1"
      opened={1}
      unsent={unsent}
      started
      canSend
      turn={IDLE}
      onSend={onSend}
      onSendFiles={async () => ({ sessionId: "code-1", files: [] })}
      onStop={() => {}}
      codeSession={CODE_SESSION}
    />,
    { wrapper },
  );
  return { reads, user: userEvent.setup() };
}

describe("Code Mode UI in CodeReplyView", () => {
  afterEach(() => {
    signIn.verdict = "signed-in";
  });

  it("renders a CodeScript step with call count, mutated badge, output, spilled path, and collapsible code", async () => {
    const user = userEvent.setup();
    renderReply(
      reply([
        step(
          "sc1",
          "CodeScript",
          { code: "const files = await tools.glob('src/**/*.ts');\nprint(files.length);" },
          {
            detail: {
              kind: "script",
              tool_calls: 12,
              mutated: true,
              output: "updated 4 files\nall checks green",
              spilled_path: "/tmp/code-script-out.txt",
            },
          },
        ),
      ]),
    );

    const card = document.querySelector<HTMLDetailsElement>("[data-code-script]");
    expect(card).not.toBeNull();
    if (!card) return;
    expect(card.open).toBe(false);
    expect(within(card).getByText("Script")).toBeInTheDocument();
    expect(within(card).getByText("12 calls")).toBeInTheDocument();
    expect(within(card).getByText("mutated")).toBeInTheDocument();
    expect(within(card).getByRole("status")).toHaveTextContent("done");

    await user.click(within(card).getByText("Script"));
    expect(card.open).toBe(true);
    expect(within(card).getByLabelText("Script output")).toHaveTextContent("updated 4 files");
    expect(within(card).getByText("/tmp/code-script-out.txt")).toBeInTheDocument();

    const codeDetails = card.querySelector<HTMLDetailsElement>("[data-code-script-code]");
    expect(codeDetails).not.toBeNull();
    expect(codeDetails?.open).toBe(false);
    await user.click(within(card).getByText("View script"));
    expect(codeDetails?.open).toBe(true);
    expect(within(card).getByLabelText("Script source")).toHaveTextContent("tools.glob");
  });

  it("shows live output while running and timed out status when timed_out is true", () => {
    renderReply(
      reply([
        step(
          "sc-run",
          "CodeScript",
          { code: "await tools.shell('bun test');" },
          { state: "running", output: "running tests..." },
        ),
        step(
          "sc-timeout",
          "CodeScript",
          { code: "while (true) {}" },
          {
            state: "failed",
            detail: {
              kind: "script",
              tool_calls: 1,
              timed_out: true,
              output: "partial log",
            },
          },
        ),
      ]),
    );

    const cards = [...document.querySelectorAll<HTMLDetailsElement>("[data-code-script]")];
    expect(cards).toHaveLength(2);
    expect(cards[0]?.open).toBe(true);
    expect(within(cards[0] as HTMLElement).getByRole("status")).toHaveTextContent("running");
    expect(within(cards[0] as HTMLElement).getByLabelText("Script output")).toHaveTextContent(
      "running tests...",
    );

    expect(cards[1]?.open).toBe(false);
    expect(within(cards[1] as HTMLElement).getByText("1 call")).toBeInTheDocument();
    expect(within(cards[1] as HTMLElement).getByRole("status")).toHaveTextContent("timed out");
    expect(within(cards[1] as HTMLElement).queryByText("mutated")).not.toBeInTheDocument();
  });

  it("groups CodeSkill steps cleanly alongside read and search steps", () => {
    renderReply(
      reply([
        step(
          "r1",
          "CodeRead",
          { path: "src/app.ts" },
          { detail: { kind: "read", path: "src/app.ts" } },
        ),
        step("sk1", "CodeSkill", { name: "tla-plus", category: "formal" }),
      ]),
    );

    const group = document.querySelector<HTMLDetailsElement>("[data-code-reads]");
    expect(group).not.toBeNull();
    expect(group?.querySelector("summary")).toHaveTextContent("Read 1 file · 1 skill");
    expect(
      within(group as HTMLElement).getAllByText("tla-plus", { selector: "code" }).length,
    ).toBeGreaterThan(0);
    expect(within(group as HTMLElement).getByText("in formal")).toBeInTheDocument();
  });
});

describe("Repo hierarchical coding skills in /skill autocomplete", () => {
  it("lists repo-local coding skills ahead of profile skills, deduplicates by name, and shows category", async () => {
    const { reads, user } = startComposer();
    const box = screen.getByRole("textbox", { name: "Message Atlas" });

    await user.type(box, "/");

    const list = await screen.findByRole("listbox", { name: "Skill suggestions" });
    const options = within(list).getAllByRole("option");
    expect(options.map((option) => option.textContent)).toEqual([
      "/shipWorkflow · Check diff, run tests, commit, push, and open a draft PR",
      "/tla-plusformal · TLA+ verification workflow",
      "/reviewquality · Repo-specific review checklist",
      "/refactorClean up code structure",
    ]);
    expect(reads.some((r) => r.method === "code_session.skills")).toBe(true);

    await user.click(options[1] as HTMLElement);
    expect(box).toHaveValue("/tla-plus ");
    expect(screen.queryByRole("listbox", { name: "Skill suggestions" })).not.toBeInTheDocument();
  });
});
