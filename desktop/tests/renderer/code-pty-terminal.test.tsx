// Component tests for the multi-tab embedded interactive PTY terminal in CodeWorkspacePane.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { atom } from "nanostores";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  CodePtyBridge,
  CodePtyCreateParams,
  CodePtyCreateResult,
  CodePtyDataEvent,
  CodePtyExitEvent,
} from "../../src/preload/edges/code-pty";
import { EngineContext } from "../../src/renderer/api/engine-context";
import type { ChatStores } from "../../src/renderer/app/session/chat-context";
import { ChatContext } from "../../src/renderer/app/session/chat-context";
import type { Reply } from "../../src/renderer/store/chat";
import type { EngineClient } from "../../src/shared/engine-client";
import { DEV_SERVER, fakeBridge } from "./fake-bridge";
import { FakeComputer } from "./fake-grants";

interface FakeXtermInstance {
  cols: number;
  rows: number;
  options: Record<string, unknown>;
  written: string[];
  focused: number;
  disposed: boolean;
  host: HTMLElement | null;
  emitInput: (data: string) => void;
}

const xtermInstances: FakeXtermInstance[] = [];

vi.mock("@xterm/xterm/css/xterm.css", () => ({}));

vi.mock("@xterm/xterm", () => {
  class FakeTerminal {
    cols = 80;
    rows = 24;
    options: Record<string, unknown>;
    private readonly dataListeners = new Set<(data: string) => void>();
    private readonly record: FakeXtermInstance;

    constructor(options: Record<string, unknown> = {}) {
      this.options = { ...options };
      this.record = {
        cols: this.cols,
        rows: this.rows,
        options: this.options,
        written: [],
        focused: 0,
        disposed: false,
        host: null,
        emitInput: (data: string) => {
          for (const listener of this.dataListeners) listener(data);
        },
      };
      xtermInstances.push(this.record);
    }

    loadAddon(addon: { activate?: (term: unknown) => void }) {
      addon.activate?.(this);
    }

    open(host: HTMLElement) {
      this.record.host = host;
      const screenEl = document.createElement("div");
      screenEl.setAttribute("data-fake-xterm", "");
      host.appendChild(screenEl);
    }

    write(data: string) {
      this.record.written.push(data);
      const screenEl = this.record.host?.querySelector("[data-fake-xterm]");
      if (screenEl) screenEl.textContent = (screenEl.textContent ?? "") + data;
    }

    focus() {
      this.record.focused += 1;
    }

    onData(listener: (data: string) => void) {
      this.dataListeners.add(listener);
      return {
        dispose: () => {
          this.dataListeners.delete(listener);
        },
      };
    }

    dispose() {
      this.record.disposed = true;
      this.dataListeners.clear();
    }
  }
  return { Terminal: FakeTerminal };
});

vi.mock("@xterm/addon-fit", () => {
  class FakeFitAddon {
    private term: { cols: number; rows: number } | null = null;
    activate(term: { cols: number; rows: number }) {
      this.term = term;
    }
    fit() {
      if (this.term) {
        this.term.cols = 104;
        this.term.rows = 30;
      }
    }
  }
  return { FitAddon: FakeFitAddon };
});

const { CodeWorkspacePane } = await import("../../src/renderer/app/session/CodeWorkspacePane");

interface FakePtyHarness {
  bridge: CodePtyBridge;
  created: CodePtyCreateParams[];
  writes: { ptyId: string; data: string }[];
  resizes: { ptyId: string; cols: number; rows: number }[];
  killed: string[];
  emitData: (ptyId: string, data: string) => void;
  emitExit: (ptyId: string, exitCode: number | null) => void;
  nextCreateError: string | null;
}

function makeFakePty(): FakePtyHarness {
  let seq = 0;
  const dataListeners = new Set<(event: CodePtyDataEvent) => void>();
  const exitListeners = new Set<(event: CodePtyExitEvent) => void>();
  const created: CodePtyCreateParams[] = [];
  const writes: { ptyId: string; data: string }[] = [];
  const resizes: { ptyId: string; cols: number; rows: number }[] = [];
  const killed: string[] = [];

  const harness: FakePtyHarness = {
    nextCreateError: null,
    created,
    writes,
    resizes,
    killed,
    emitData: (ptyId, data) => {
      for (const listener of dataListeners) listener({ ptyId, data });
    },
    emitExit: (ptyId, exitCode) => {
      for (const listener of exitListeners) listener({ ptyId, exitCode, signal: null });
    },
    bridge: {
      create: async (params): Promise<CodePtyCreateResult> => {
        created.push(params);
        if (harness.nextCreateError) {
          const error = harness.nextCreateError;
          harness.nextCreateError = null;
          return { ok: false, error };
        }
        seq += 1;
        return {
          ok: true,
          ptyId: `pty-${seq}`,
          pid: 1000 + seq,
          cwd: params.cwd,
          shell: "/bin/zsh",
        };
      },
      write: (ptyId, data) => {
        writes.push({ ptyId, data });
      },
      resize: (ptyId, cols, rows) => {
        resizes.push({ ptyId, cols, rows });
      },
      kill: async (ptyId) => {
        killed.push(ptyId);
      },
      onData: (listener) => {
        dataListeners.add(listener);
        return () => dataListeners.delete(listener);
      },
      onExit: (listener) => {
        exitListeners.add(listener);
        return () => exitListeners.delete(listener);
      },
    },
  };
  return harness;
}

function renderCodePane(options: {
  sessionId?: string;
  workspaceRoot?: string;
  initialTab?: "changes" | "terminal" | "browser";
  pty?: FakePtyHarness | null;
  messages?: Reply[];
}) {
  const sessionId = options.sessionId ?? "code-1";
  const workspaceRoot = options.workspaceRoot ?? "/work/atlas";
  const baseBridge = fakeBridge({
    computer: new FakeComputer(),
    server: DEV_SERVER,
    checked: () => "signed-in",
  });
  window.atlas = options.pty ? { ...baseBridge, codePty: options.pty.bridge } : baseBridge;

  const answer = async (method: string) => {
    if (method === "code_git.status") {
      return { root: workspaceRoot, branch: "main", files: [] };
    }
    if (method === "code_git.diff") {
      return { root: workspaceRoot, diff: "", added: 0, removed: 0 };
    }
    throw new Error(`Unexpected ${method}`);
  };
  const client = { request: answer, once: answer } as unknown as EngineClient;
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const reply = { id: "r1", role: "atlas", parts: [] } as unknown as Reply;
  const stores = {
    chat: { $chat: atom({ sessionId, messages: options.messages ?? [reply] }) },
  } as unknown as ChatStores;

  const ui = (sid: string) => (
    <QueryClientProvider client={queries}>
      <EngineContext value={client}>
        <ChatContext value={stores}>
          <CodeWorkspacePane sessionId={sid} initialTab={options.initialTab ?? "terminal"} />
        </ChatContext>
      </EngineContext>
    </QueryClientProvider>
  );

  const view = render(ui(sessionId));
  return {
    view,
    rerenderSession: (nextId: string) => view.rerender(ui(nextId)),
    user: userEvent.setup(),
  };
}

afterEach(() => {
  xtermInstances.length = 0;
});

describe("CodePtyTerminal inside CodeWorkspacePane", () => {
  it("defaults to Interactive PTY mode, streams I/O, supports multiple tabs, and kills closed tabs", async () => {
    const pty = makeFakePty();
    const { user } = renderCodePane({ pty });

    await waitFor(() => expect(pty.created).toHaveLength(1));
    expect(pty.created[0]?.cwd).toBe("/work/atlas");
    expect(screen.getByRole("tab", { name: "Terminal 1" })).toHaveAttribute(
      "aria-selected",
      "true",
    );

    act(() => {
      pty.emitData("pty-1", "atlas$ ready\r\n");
    });
    expect(xtermInstances[0]?.written).toContain("atlas$ ready\r\n");

    act(() => {
      xtermInstances[0]?.emitInput("ls -la\r");
    });
    expect(pty.writes).toEqual([{ ptyId: "pty-1", data: "ls -la\r" }]);

    await user.click(screen.getByRole("button", { name: "New terminal" }));
    await waitFor(() => expect(pty.created).toHaveLength(2));
    expect(screen.getByRole("tab", { name: "Terminal 2" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(pty.killed).toEqual([]);

    await user.click(screen.getByRole("button", { name: "Close Terminal 2" }));
    await waitFor(() => expect(pty.killed).toEqual(["pty-2"]));
    expect(screen.getByRole("tab", { name: "Terminal 1" })).toHaveAttribute(
      "aria-selected",
      "true",
    );

    await user.click(screen.getByRole("button", { name: "Close Terminal 1" }));
    await waitFor(() => expect(pty.killed).toEqual(["pty-2", "pty-1"]));
    expect(screen.getByText("No interactive terminals open.")).toBeInTheDocument();

    await user.click(screen.getAllByRole("button", { name: "New terminal" })[0] as HTMLElement);
    await waitFor(() => expect(pty.created).toHaveLength(3));
    expect(screen.getByRole("tab", { name: "Terminal 3" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("auto-fits via ResizeObserver and propagates resize dimensions to codePty", async () => {
    const observers: { callback: ResizeObserverCallback }[] = [];
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(callback: ResizeObserverCallback) {
          observers.push({ callback });
        }
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    );
    const pty = makeFakePty();
    renderCodePane({ pty });

    await waitFor(() => expect(pty.created).toHaveLength(1));
    const host = xtermInstances[0]?.host;
    expect(host).not.toBeNull();
    if (host) {
      Object.defineProperty(host, "clientWidth", { value: 640, configurable: true });
      Object.defineProperty(host, "clientHeight", { value: 360, configurable: true });
    }
    act(() => {
      for (const observer of observers) observer.callback([], {} as ResizeObserver);
    });
    await waitFor(() =>
      expect(pty.resizes).toContainEqual({ ptyId: "pty-1", cols: 104, rows: 30 }),
    );
  });

  it("shows exit state with Restart, and preserves live PTY across Agent log and Changes switches", async () => {
    const pty = makeFakePty();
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
          output: "all pass\n",
          detail: { kind: "shell", exit_code: 0, output: "all pass\n", running: false },
        },
      ],
    } as unknown as Reply;
    const { user, rerenderSession } = renderCodePane({ pty, messages: [shellReply] });

    await waitFor(() => expect(pty.created).toHaveLength(1));

    const viewToggle = screen.getByRole("radiogroup", { name: "Terminal view" });
    await user.click(within(viewToggle).getByRole("radio", { name: "Agent log" }));
    expect(screen.getByRole("list", { name: "Shell commands" })).toBeInTheDocument();
    expect(pty.killed).toEqual([]);

    await user.click(within(viewToggle).getByRole("radio", { name: "Interactive" }));
    expect(pty.created).toHaveLength(1);

    await user.click(screen.getByRole("tab", { name: /Changes/ }));
    await user.click(screen.getByRole("tab", { name: "Terminal" }));
    expect(pty.created).toHaveLength(1);
    expect(pty.killed).toEqual([]);

    act(() => {
      pty.emitExit("pty-1", 0);
    });
    expect(await screen.findByText("Process exited (code 0).")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Restart" }));
    await waitFor(() => expect(pty.created).toHaveLength(2));

    rerenderSession("code-2");
    await waitFor(() => expect(pty.killed).toContain("pty-2"));
  });

  it("detects localhost URLs from PTY output with ANSI codes and opens Browser tab", async () => {
    const pty = makeFakePty();
    const { user } = renderCodePane({ pty });

    await waitFor(() => expect(pty.created).toHaveLength(1));
    act(() => {
      pty.emitData("pty-1", "\x1b[32mLocal:\x1b[0m http://localhost:5173/\r\n");
    });

    const openBtn = await screen.findByRole("button", { name: "Open Browser" });
    await user.click(openBtn);
    expect(screen.getByRole("tab", { name: "Browser" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByTitle("Browser preview")).toHaveAttribute("src", "http://localhost:5173/");
  });

  it("handles PTY creation errors cleanly and falls back to Agent log when codePty is absent", async () => {
    const pty = makeFakePty();
    pty.nextCreateError = "python3 not found";
    const { user, view } = renderCodePane({ pty });

    expect(await screen.findByText("python3 not found")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Open agent log" }));
    expect(screen.getByRole("textbox", { name: "Run shell command" })).toBeInTheDocument();
    view.unmount();

    renderCodePane({ pty: null });
    expect(screen.queryByRole("radiogroup", { name: "Terminal view" })).not.toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Run shell command" })).toBeInTheDocument();
  });
});
