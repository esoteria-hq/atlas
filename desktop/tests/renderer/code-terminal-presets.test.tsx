// Store and component tests for saved workspace and terminal presets in Atlas Code.
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type {
  CodePtyBridge,
  CodePtyCreateParams,
  CodePtyCreateResult,
  CodePtyDataEvent,
  CodePtyExitEvent,
} from "../../src/preload/edges/code-pty";
import {
  $customCodePresets,
  BUILT_IN_CODE_PRESETS,
  deleteCodePreset,
  hydrateCodePresets,
  listPresetsForWorkspace,
  resetCodePresets,
  saveCodePreset,
} from "../../src/renderer/store/code-presets";

vi.mock("@xterm/xterm/css/xterm.css", () => ({}));

vi.mock("@xterm/xterm", () => {
  class FakeTerminal {
    cols = 80;
    rows = 24;
    options: Record<string, unknown>;
    constructor(options: Record<string, unknown> = {}) {
      this.options = { ...options };
    }
    loadAddon() {}
    open(host: HTMLElement) {
      const el = document.createElement("div");
      el.setAttribute("data-fake-xterm", "");
      host.appendChild(el);
    }
    write() {}
    focus() {}
    onData() {
      return { dispose: () => {} };
    }
    dispose() {}
  }
  return { Terminal: FakeTerminal };
});

vi.mock("@xterm/addon-fit", () => {
  class FakeFitAddon {
    activate() {}
    fit() {}
  }
  return { FitAddon: FakeFitAddon };
});

const { CodePtyTerminal } = await import("../../src/renderer/app/session/CodePtyTerminal");

const STORAGE_KEY = "atlas:code-terminal-presets:v1";

interface FakePtyHarness {
  bridge: CodePtyBridge;
  created: CodePtyCreateParams[];
  writes: { ptyId: string; data: string }[];
  killed: string[];
  emitExit: (ptyId: string, exitCode: number | null) => void;
}

function makeFakePty(): FakePtyHarness {
  let seq = 0;
  const dataListeners = new Set<(event: CodePtyDataEvent) => void>();
  const exitListeners = new Set<(event: CodePtyExitEvent) => void>();
  const created: CodePtyCreateParams[] = [];
  const writes: { ptyId: string; data: string }[] = [];
  const killed: string[] = [];

  return {
    created,
    writes,
    killed,
    emitExit: (ptyId, exitCode) => {
      for (const listener of exitListeners) listener({ ptyId, exitCode, signal: null });
    },
    bridge: {
      create: async (params): Promise<CodePtyCreateResult> => {
        created.push(params);
        seq += 1;
        return {
          ok: true,
          ptyId: `pty-${seq}`,
          pid: 2000 + seq,
          cwd: params.cwd,
          shell: "/bin/zsh",
        };
      },
      write: (ptyId, data) => {
        writes.push({ ptyId, data });
      },
      resize: () => {},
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
}

beforeEach(() => {
  localStorage.removeItem(STORAGE_KEY);
  resetCodePresets();
});

afterEach(() => {
  cleanup();
  localStorage.removeItem(STORAGE_KEY);
  resetCodePresets();
});

describe("code-presets store", () => {
  it("lists built-in presets by default and refuses deleting them", () => {
    const listed = listPresetsForWorkspace("/work/atlas");
    expect(listed.map((preset) => preset.name)).toEqual(["Claude Code", "Codex", "Antigravity"]);
    expect(listed.every((preset) => preset.builtIn === true)).toBe(true);
    expect(deleteCodePreset(BUILT_IN_CODE_PRESETS[0]?.id ?? "builtin:claude")).toBe(false);
    expect(listPresetsForWorkspace("/work/atlas")).toHaveLength(BUILT_IN_CODE_PRESETS.length);
  });

  it("persists per-repo and global presets, scopes cleanly, and deletes or resets", () => {
    const repoPreset = saveCodePreset({
      name: "Dev server",
      command: "bun run dev",
      workspaceRoot: "/work/atlas/",
      previewUrl: "localhost:5173",
    });
    const globalPreset = saveCodePreset({
      name: "Test watch",
      command: "bun test --watch",
      workspaceRoot: null,
    });

    expect(repoPreset).not.toBeNull();
    expect(repoPreset?.workspaceRoot).toBe("/work/atlas");
    expect(repoPreset?.previewUrl).toBe("http://localhost:5173");
    expect(globalPreset?.workspaceRoot).toBeNull();

    const stored = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "[]") as unknown[];
    expect(stored).toHaveLength(2);
    expect($customCodePresets.get()).toHaveLength(2);

    const atlasList = listPresetsForWorkspace("/work/atlas");
    expect(atlasList.map((preset) => preset.name)).toEqual([
      "Test watch",
      "Dev server",
      "Claude Code",
      "Codex",
      "Antigravity",
    ]);

    const otherList = listPresetsForWorkspace("/work/other");
    expect(otherList.map((preset) => preset.name)).toEqual([
      "Test watch",
      "Claude Code",
      "Codex",
      "Antigravity",
    ]);

    expect(saveCodePreset({ name: "   ", command: "ls", workspaceRoot: null })).toBeNull();
    expect(saveCodePreset({ name: "Empty", command: "  ", workspaceRoot: null })).toBeNull();

    expect(deleteCodePreset(repoPreset?.id ?? "")).toBe(true);
    expect(deleteCodePreset("preset:missing")).toBe(false);
    expect(listPresetsForWorkspace("/work/atlas").map((preset) => preset.name)).toEqual([
      "Test watch",
      "Claude Code",
      "Codex",
      "Antigravity",
    ]);

    resetCodePresets();
    expect(localStorage.getItem(STORAGE_KEY)).toBeNull();
    expect(listPresetsForWorkspace("/work/atlas")).toHaveLength(BUILT_IN_CODE_PRESETS.length);
  });

  it("recovers cleanly from corrupt JSON, non-arrays, invalid entries, and built-in collisions", () => {
    localStorage.setItem(STORAGE_KEY, "{not valid json");
    expect(hydrateCodePresets()).toEqual([]);

    localStorage.setItem(STORAGE_KEY, JSON.stringify({ nope: true }));
    expect(hydrateCodePresets()).toEqual([]);

    localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify([
        { id: "builtin:claude", name: "Fake", command: "rm -rf", workspaceRoot: null },
        { id: "p1", name: "Valid", command: "bun dev", workspaceRoot: "/work/a", builtIn: true },
        { id: "p1", name: "Duplicate", command: "echo dup", workspaceRoot: null },
        { id: "p2", name: "", command: "ls", workspaceRoot: null },
        {
          id: "p3",
          name: "BadUrl",
          command: "bun dev",
          workspaceRoot: null,
          previewUrl: "javascript:alert(1)",
        },
        "not-an-object",
      ]),
    );
    const hydrated = hydrateCodePresets();
    expect(hydrated).toEqual([
      { id: "p1", name: "Valid", command: "bun dev", workspaceRoot: "/work/a" },
      { id: "p3", name: "BadUrl", command: "bun dev", workspaceRoot: null },
    ]);
  });
});

describe("CodeTerminalPresets inside CodePtyTerminal", () => {
  it("launches a built-in CLI preset into a named PTY tab and writes its command once ready", async () => {
    const pty = makeFakePty();
    const onDetectedUrl = vi.fn();
    const user = userEvent.setup();

    render(
      <CodePtyTerminal
        bridge={pty.bridge}
        workspaceRoot="/work/atlas"
        detectedUrl={null}
        onOpenBrowser={vi.fn()}
        onDetectedUrl={onDetectedUrl}
        onOpenAgentLog={vi.fn()}
      />,
    );

    await waitFor(() => expect(pty.created).toHaveLength(1));

    const trigger = screen.getByRole("button", { name: "Presets · 3" });
    await user.click(trigger);

    const menu = await screen.findByLabelText("Terminal presets");
    expect(within(menu).getByText("Quick launch · 3")).toBeInTheDocument();
    expect(
      within(menu).queryByRole("button", { name: /Delete Claude Code/ }),
    ).not.toBeInTheDocument();

    await user.click(within(menu).getByRole("button", { name: /Claude Code/ }));

    await waitFor(() => expect(pty.created).toHaveLength(2));
    expect(pty.created[1]?.cwd).toBe("/work/atlas");
    expect(screen.getByRole("tab", { name: "Claude Code" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    await waitFor(() => expect(pty.writes).toContainEqual({ ptyId: "pty-2", data: "claude\r" }));
    expect(onDetectedUrl).not.toHaveBeenCalled();

    act(() => {
      pty.emitExit("pty-2", 0);
    });
    await user.click(await screen.findByRole("button", { name: "Restart" }));
    await waitFor(() => expect(pty.created).toHaveLength(3));
    await waitFor(() => expect(pty.writes).toContainEqual({ ptyId: "pty-3", data: "claude\r" }));
  });

  it("creates, validates, launches with previewUrl, scopes, and deletes custom presets", async () => {
    const pty = makeFakePty();
    const onDetectedUrl = vi.fn();
    const user = userEvent.setup();

    const view = render(
      <CodePtyTerminal
        bridge={pty.bridge}
        workspaceRoot="/work/atlas"
        detectedUrl={null}
        onOpenBrowser={vi.fn()}
        onDetectedUrl={onDetectedUrl}
        onOpenAgentLog={vi.fn()}
      />,
    );

    await waitFor(() => expect(pty.created).toHaveLength(1));

    await user.click(screen.getByRole("button", { name: "Presets · 3" }));
    await user.click(await screen.findByRole("button", { name: "New preset" }));

    const form = screen.getByRole("form", { name: "New terminal preset" });
    await user.click(within(form).getByRole("button", { name: "Save preset" }));
    expect(within(form).getByRole("alert")).toHaveTextContent("Enter a name and a command.");

    await user.type(within(form).getByLabelText("Name"), "Vite dev");
    await user.type(within(form).getByLabelText("Command"), "bun run dev");
    await user.type(within(form).getByLabelText("Preview URL (optional)"), "ftp://bad");
    await user.click(within(form).getByRole("button", { name: "Save preset" }));
    expect(within(form).getByRole("alert")).toHaveTextContent(
      "Preview URL must start with http://, https://, or localhost.",
    );

    const urlField = within(form).getByLabelText("Preview URL (optional)");
    await user.clear(urlField);
    await user.type(urlField, "http://localhost:5173");
    await user.click(within(form).getByRole("button", { name: "Save preset" }));

    expect(screen.getByRole("button", { name: "Presets · 4" })).toBeInTheDocument();
    expect(screen.getByText("Saved · 1")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "New preset" }));
    const globalForm = screen.getByRole("form", { name: "New terminal preset" });
    await user.type(within(globalForm).getByLabelText("Name"), "Git status");
    await user.type(within(globalForm).getByLabelText("Command"), "git status");
    const scopeGroup = within(globalForm).getByRole("radiogroup", { name: "Preset scope" });
    await user.click(within(scopeGroup).getByRole("radio", { name: "All repos" }));
    await user.click(within(globalForm).getByRole("button", { name: "Save preset" }));

    expect(screen.getByRole("button", { name: "Presets · 5" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /^Vite dev/ }));
    await waitFor(() => expect(pty.created).toHaveLength(2));
    expect(screen.getByRole("tab", { name: "Vite dev" })).toHaveAttribute("aria-selected", "true");
    await waitFor(() =>
      expect(pty.writes).toContainEqual({ ptyId: "pty-2", data: "bun run dev\r" }),
    );
    expect(onDetectedUrl).toHaveBeenCalledWith("http://localhost:5173");

    view.rerender(
      <CodePtyTerminal
        bridge={pty.bridge}
        workspaceRoot="/work/other"
        detectedUrl={null}
        onOpenBrowser={vi.fn()}
        onDetectedUrl={onDetectedUrl}
        onOpenAgentLog={vi.fn()}
      />,
    );
    expect(screen.getByRole("button", { name: "Presets · 4" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Presets · 4" }));
    const otherMenu = await screen.findByLabelText("Terminal presets");
    expect(within(otherMenu).queryByText("Vite dev")).not.toBeInTheDocument();
    expect(within(otherMenu).getByText("Git status")).toBeInTheDocument();

    await user.click(within(otherMenu).getByRole("button", { name: "Delete Git status" }));
    expect(within(otherMenu).queryByText("Git status")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Presets · 3" })).toBeInTheDocument();
  });
});
