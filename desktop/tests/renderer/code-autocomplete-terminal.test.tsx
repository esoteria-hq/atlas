// Live `@file` & `/skill` autocomplete in Atlas Code's Composer, and interactive manual command
// execution in CodeWorkspacePane's Terminal tab.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { atom } from "nanostores";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import type { CodeSessionView, RpcMethod, SkillView } from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import type { ChatStores } from "../../src/renderer/app/session/chat-context";
import { ChatContext } from "../../src/renderer/app/session/chat-context";
import { CodeBottomTerminal } from "../../src/renderer/app/session/CodeBottomTerminal";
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

describe("CodeWorkspacePane Terminal manual commands", () => {
  it("runs a manual command via code_session.run_command, shows output & exit code, and cycles history", async () => {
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
      chat: { $chat: atom({ sessionId: "code-1", messages: [reply] }) },
    } as unknown as ChatStores;

    render(
      <QueryClientProvider client={queries}>
        <EngineContext value={client}>
          <ChatContext value={stores}>
            <CodeWorkspacePane sessionId="code-1" initialTab="terminal" />
          </ChatContext>
        </EngineContext>
      </QueryClientProvider>,
    );

    const user = userEvent.setup();
    const input = screen.getByRole("textbox", { name: "Run command in workspace" });

    await user.type(input, "git status -s{Enter}");

    await waitFor(() => expect(ran).toEqual([{ session_id: "code-1", command: "git status -s" }]));
    const list = await screen.findByRole("list", { name: "Shell commands" });
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(1);
    const first = items[0] as HTMLElement;
    expect(within(first).getByText("Manual")).toBeInTheDocument();
    expect(within(first).getByText("sandboxed")).toBeInTheDocument();
    expect(within(first).getByRole("status")).toHaveTextContent("exit 0");
    expect(within(first).getByLabelText("Output of git status -s")).toHaveTextContent(
      "M src/reply.ts",
    );
    expect(input).toHaveValue("");

    // Run a second command, then cycle history with ArrowUp / ArrowDown.
    await user.type(input, "false{Enter}");
    await waitFor(() => expect(ran).toHaveLength(2));
    const updatedItems = within(list).getAllByRole("listitem");
    expect(updatedItems).toHaveLength(2);
    expect(within(updatedItems[1] as HTMLElement).getByRole("status")).toHaveTextContent("exit 2");

    await user.keyboard("{ArrowUp}");
    expect(input).toHaveValue("false");
    await user.keyboard("{ArrowUp}");
    expect(input).toHaveValue("git status -s");
    await user.keyboard("{ArrowDown}");
    expect(input).toHaveValue("false");
    await user.keyboard("{ArrowDown}");
    expect(input).toHaveValue("");
  });
});

describe("CodeBottomTerminal", () => {
  function setupTerminal(options: { open: boolean; onToggle?: () => void; messages?: Reply[] }) {
    const ran: { session_id: string; command: string }[] = [];
    const answer = async (method: string, params: Record<string, unknown>) => {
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
    const stores = {
      chat: { $chat: atom({ sessionId: "s1", messages: options.messages ?? [] }) },
    } as unknown as ChatStores;
    const onToggle = options.onToggle ?? vi.fn();

    render(
      <QueryClientProvider client={queries}>
        <EngineContext value={client}>
          <ChatContext value={stores}>
            <CodeBottomTerminal
              sessionId="s1"
              codeSession={SESSION}
              open={options.open}
              onToggle={onToggle}
            />
          </ChatContext>
        </EngineContext>
      </QueryClientProvider>,
    );
    return { ran, onToggle, user: userEvent.setup() };
  }

  it("renders a collapsed status bar and toggles open when clicked", async () => {
    const { onToggle, user } = setupTerminal({ open: false });
    const bar = screen.getByRole("button", { name: "Open terminal" });
    expect(bar).toHaveTextContent("Terminal");
    expect(bar).toHaveTextContent("atlas · main");
    expect(bar).toHaveTextContent("Ready");
    await user.click(bar);
    expect(onToggle).toHaveBeenCalledOnce();
  });

  it("runs manual commands, shows CodeShell steps, clears manual log, and closes", async () => {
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
    const { ran, onToggle, user } = setupTerminal({ open: true, messages: [shellReply] });

    const drawer = screen.getByRole("region", { name: "Terminal" });
    expect(within(drawer).getByText("atlas · main")).toBeVisible();
    expect(within(drawer).getByText("$ bun test")).toBeVisible();
    expect(within(drawer).getByLabelText("Output of bun test")).toHaveTextContent(
      "all tests passed",
    );

    const input = screen.getByRole("textbox", { name: "Run shell command" });
    await user.type(input, "git status -s{Enter}");
    await waitFor(() => expect(ran).toEqual([{ session_id: "s1", command: "git status -s" }]));
    expect(await screen.findByText("$ git status -s")).toBeVisible();
    expect(screen.getByLabelText("Output of git status -s")).toHaveTextContent("M src/reply.ts");

    await user.type(input, "false{Enter}");
    await waitFor(() => expect(ran).toHaveLength(2));
    expect(screen.getByLabelText("Output of false")).toHaveTextContent("command failed");

    // Clear removes manual runs while keeping Atlas CodeShell steps.
    await user.click(screen.getByRole("button", { name: "Clear" }));
    expect(screen.queryByText("$ git status -s")).toBeNull();
    expect(screen.getByText("$ bun test")).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Close terminal" }));
    expect(onToggle).toHaveBeenCalledOnce();
  });
});
