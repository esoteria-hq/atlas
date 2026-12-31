// Live `@file` & `/skill` autocomplete in Atlas Code's Composer, plus interactive manual commands
// and live Browser preview in CodeWorkspacePane.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { atom } from "nanostores";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import type { CodeSessionView, RpcMethod, SkillView } from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { BoxHandlesContext, createBoxHandles } from "../../src/renderer/app/session/box-handle";
import type { ChatStores } from "../../src/renderer/app/session/chat-context";
import { ChatContext } from "../../src/renderer/app/session/chat-context";
import { CodeWorkspacePane } from "../../src/renderer/app/session/CodeWorkspacePane";
import { Composer } from "../../src/renderer/app/session/Composer";
import type { Reply } from "../../src/renderer/store/chat";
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

const WORKSPACE_FILES = [
  "README.md",
  "src/app.ts",
  "src/reply.ts",
  "src/report.ts",
  "tests/reply.test.ts",
];

const SKILLS: SkillView[] = [
  {
    id: "review",
    name: "Code Review",
    description: "Review changes for bugs and style",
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
  {
    id: "disabled-rev",
    name: "Disabled Review",
    description: "Should not show",
    origin: "builtin",
    version: "1.0.0",
    enabled: false,
    problem: null,
  },
];

function startComposer(codeSession: CodeSessionView | null) {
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
    if (method === "code_git.files")
      return Promise.resolve({ files: WORKSPACE_FILES, truncated: false });
    if (method === "code_git.status")
      return Promise.resolve({ root: "/work/atlas", branch: "main", files: [] });
    if (method === "code_git.worktrees")
      return Promise.resolve({ root: "/work/atlas", worktrees: [], branches: ["main"] });
    if (method === "skill.list") return Promise.resolve({ skills: SKILLS });
    if (method === "connector.list") return Promise.resolve({ connectors: [] });
    return Promise.reject(new Error(`unmocked ${method}`));
  }) as never);
  vi.spyOn(client, "once").mockImplementation(((method: string) => {
    return Promise.resolve({ method });
  }) as never);

  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queries}>
      <EngineContext value={client}>{children}</EngineContext>
    </QueryClientProvider>
  );
  const unsent = createUnsent();
  const onSend = vi.fn(() => true);
  const view = render(
    <Composer
      sessionId="s1"
      opened={1}
      unsent={unsent}
      started
      canSend
      turn={IDLE}
      onSend={onSend}
      onSendFiles={async () => ({ sessionId: "s1", files: [] })}
      onStop={() => {}}
      codeSession={codeSession}
    />,
    { wrapper },
  );
  return { view, reads, onSend, user: userEvent.setup() };
}

describe("Atlas Code composer autocomplete", () => {
  it("lists matching workspace files on @query and inserts the picked path on Enter", async () => {
    const { reads, user } = startComposer(SESSION);
    const box = screen.getByRole("textbox", { name: "Message Atlas" });

    await user.type(box, "Check @reply");

    const list = await screen.findByRole("listbox", { name: "File suggestions" });
    const options = within(list).getAllByRole("option");
    expect(options.map((o) => o.textContent)).toEqual(["src/reply.ts", "tests/reply.test.ts"]);
    expect(reads.some((r) => r.method === "code_git.files")).toBe(true);

    await user.keyboard("{Enter}");
    expect(box).toHaveValue("Check @src/reply.ts ");
    expect(screen.queryByRole("listbox", { name: "File suggestions" })).not.toBeInTheDocument();
  });

  it("lists enabled matching skills on /query and inserts /skill on click", async () => {
    const { user } = startComposer(SESSION);
    const box = screen.getByRole("textbox", { name: "Message Atlas" });

    await user.type(box, "/rev");

    const list = await screen.findByRole("listbox", { name: "Skill suggestions" });
    const options = within(list).getAllByRole("option");
    expect(options).toHaveLength(1);
    expect(options[0]).toHaveTextContent("/review");
    expect(options[0]).toHaveTextContent("Review changes for bugs and style");
    expect(screen.queryByText(/disabled-rev/)).not.toBeInTheDocument();

    await user.click(options[0] as HTMLElement);
    expect(box).toHaveValue("/review ");
    expect(screen.queryByRole("listbox", { name: "Skill suggestions" })).not.toBeInTheDocument();
  });

  it("does not open CodeAutocompleteMenu on / in a regular chat", async () => {
    const { reads, user } = startComposer(null);
    const box = screen.getByRole("textbox", { name: "Message Atlas" });

    await user.type(box, "/rev");

    expect(screen.queryByRole("listbox", { name: "Skill suggestions" })).not.toBeInTheDocument();
    expect(screen.queryByRole("listbox", { name: "File suggestions" })).not.toBeInTheDocument();
    expect(reads.some((r) => r.method === "skill.list")).toBe(false);
    expect(reads.some((r) => r.method === "code_git.files")).toBe(false);
  });
});

describe("CodeWorkspacePane Terminal and Browser tabs", () => {
  function renderWorkspace(
    options: { messages?: Reply[]; initialTab?: "changes" | "terminal" | "browser" } = {},
  ) {
    const ran: { session_id: string; command: string }[] = [];
    const answer = async (method: string, params: Record<string, unknown>) => {
      if (method === "code_git.status") {
        return { root: "/work/atlas", branch: "main", files: [] };
      }
      if (method === "code_session.run_command") {
        const command = String(params.command);
        ran.push({ session_id: String(params.session_id), command });
        if (command === "git status -s") {
          return {
            command,
            exit_code: 0,
            output: " M src/reply.ts\n",
            sandboxed: true,
          };
        }
        if (command === "bun dev") {
          return {
            command,
            exit_code: 0,
            output: "Ready on http://localhost:3000\n",
            sandboxed: false,
          };
        }
        return {
          command,
          exit_code: 2,
          output: "command failed\n",
          sandboxed: false,
        };
      }
      throw new Error(`Unexpected ${method}`);
    };
    const client = { request: answer, once: answer } as unknown as EngineClient;
    const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const reply = { id: "r1", role: "atlas", parts: [] } as unknown as Reply;
    const stores = {
      chat: { $chat: atom({ sessionId: "code-1", messages: options.messages ?? [reply] }) },
    } as unknown as ChatStores;
    const box = createBoxHandles();
    const put = vi.fn(() => true);
    const focus = vi.fn();
    box.attach({ focus, put, ask: () => false, stageMarkup: () => false });

    render(
      <QueryClientProvider client={queries}>
        <EngineContext value={client}>
          <BoxHandlesContext value={box}>
            <ChatContext value={stores}>
              <CodeWorkspacePane sessionId="code-1" initialTab={options.initialTab ?? "terminal"} />
            </ChatContext>
          </BoxHandlesContext>
        </EngineContext>
      </QueryClientProvider>,
    );
    return { ran, put, focus, user: userEvent.setup() };
  }

  it("runs manual commands, shows output & exit code, cycles history, and clears manual runs", async () => {
    const shellReply = {
      id: "r1",
      role: "atlas",
      parts: [
        {
          kind: "tool",
          callId: "c1",
          name: "CodeShell",
          state: "done",
          arguments: { command: "bun test" },
          output: "all tests passed\n",
          detail: { kind: "shell", exit_code: 0, output: "all tests passed\n", running: false },
        },
      ],
    } as unknown as Reply;
    const { ran, user } = renderWorkspace({ messages: [shellReply] });
    const input = screen.getByRole("textbox", { name: "Run shell command" });

    await user.type(input, "git status -s{Enter}");

    await waitFor(() => expect(ran).toEqual([{ session_id: "code-1", command: "git status -s" }]));
    const list = await screen.findByRole("list", { name: "Shell commands" });
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    const manual = items[1] as HTMLElement;
    expect(within(manual).getByText("Manual")).toBeInTheDocument();
    expect(within(manual).getByText("sandboxed")).toBeInTheDocument();
    expect(within(manual).getByRole("status")).toHaveTextContent("exit 0");
    expect(within(manual).getByLabelText("Output of git status -s")).toHaveTextContent(
      "M src/reply.ts",
    );
    expect(input).toHaveValue("");

    // Run a second command, then cycle history with ArrowUp / ArrowDown.
    await user.type(input, "false{Enter}");
    await waitFor(() => expect(ran).toHaveLength(2));
    const updatedItems = within(list).getAllByRole("listitem");
    expect(updatedItems).toHaveLength(3);
    expect(within(updatedItems[2] as HTMLElement).getByRole("status")).toHaveTextContent("exit 2");

    await user.keyboard("{ArrowUp}");
    expect(input).toHaveValue("false");
    await user.keyboard("{ArrowUp}");
    expect(input).toHaveValue("git status -s");
    await user.keyboard("{ArrowDown}");
    expect(input).toHaveValue("false");
    await user.keyboard("{ArrowDown}");
    expect(input).toHaveValue("");

    // Clear removes manual runs while keeping Atlas CodeShell steps.
    await user.click(screen.getByRole("button", { name: "Clear" }));
    expect(within(list).getAllByRole("listitem")).toHaveLength(1);
    expect(within(list).getByLabelText("Output of bun test")).toHaveTextContent("all tests passed");
  });

  it("detects a localhost dev server, opens the Browser tab, navigates URLs, and sends URL to composer", async () => {
    const { put, focus, user } = renderWorkspace();
    const input = screen.getByRole("textbox", { name: "Run shell command" });

    await user.type(input, "bun dev{Enter}");

    const openBtn = await screen.findByRole("button", { name: "Open Browser" });
    expect(screen.getByText(/Dev server listening on/)).toBeInTheDocument();
    await user.click(openBtn);

    expect(screen.getByRole("tab", { name: "Browser" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByTitle("Browser preview")).toHaveAttribute("src", "http://localhost:3000");

    const urlBox = screen.getByRole("textbox", { name: "Preview URL" });
    expect(urlBox).toHaveValue("http://localhost:3000");
    await user.clear(urlBox);
    await user.type(urlBox, "localhost:5173{Enter}");

    expect(urlBox).toHaveValue("http://localhost:5173");
    expect(screen.getByTitle("Browser preview")).toHaveAttribute("src", "http://localhost:5173");
    expect(screen.getByText("localhost:5173")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Send URL" }));
    expect(put).toHaveBeenCalledWith(
      "Inspect the preview at http://localhost:5173",
      "Browser preview",
    );
    expect(focus).toHaveBeenCalledOnce();
  });
});
