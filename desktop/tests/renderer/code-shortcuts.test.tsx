// Custom Atlas Code keyboard shortcuts: combo utilities, persistent store with conflict checks,
// editable ShortcutsModal UI, and live keyboard dispatch in Code sessions.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CodeSessionBadge, CodeSessionView } from "../../src/contract/generated";
import { ShortcutsModal } from "../../src/renderer/app/shell/ShortcutsModal";
import { $recordingShortcut, useCodeShortcuts } from "../../src/renderer/lib/use-custom-shortcut";
import {
  $codeShortcuts,
  CODE_SHORTCUT_ACTIONS,
  comboFromKeyEvent,
  DEFAULT_CODE_SHORTCUTS,
  formatShortcutKeys,
  isReservedCombo,
  matchesShortcut,
  normalizeCombo,
  reloadCodeShortcutsFromStorage,
  resetCodeShortcut,
  resetCodeShortcuts,
  setCodeShortcut,
} from "../../src/renderer/store/code-shortcuts";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { openSessionPage } from "./open-session";

const STORAGE_KEY = "atlas:code-shortcuts:v1";
const WORKSPACE = "/Users/dev/src/atlas";
const WORKTREE = "/Users/dev/src/.atlas-worktrees/atlas-split";

function makeCodeEngine() {
  const engine = new FakeEngine();
  const badges: Record<string, CodeSessionBadge> = {
    "code-1": { workspace: WORKSPACE, branch: "main" },
    "code-2": { workspace: WORKTREE, branch: "atlas/split" },
  };
  const views: Record<string, CodeSessionView> = {
    "code-1": {
      session_id: "code-1",
      workspace_root: WORKSPACE,
      repo: "esoteria-hq/atlas",
      branch: "main",
      approval_mode: "ask",
      harness: "atlas",
      title: "Shortcut thread",
    },
    "code-2": {
      session_id: "code-2",
      workspace_root: WORKTREE,
      repo: "esoteria-hq/atlas",
      branch: "atlas/split",
      approval_mode: "ask",
      harness: "codex",
      title: "Split target",
    },
  };
  engine.handlers["session.list"] = (_params, { answer }) =>
    answer({
      sessions: engine.stored
        .listed()
        .map((entry) => ({ ...entry, code: badges[entry.id] ?? null })),
    });
  engine.handlers["code_session.list"] = (_params, { answer }) =>
    answer({ sessions: Object.values(views) });
  engine.handlers["code_session.get"] = (params, { answer }) =>
    answer({ session: views[params.session_id] ?? null });
  engine.handlers["code_git.status"] = (_params, { answer }) =>
    answer({ root: WORKSPACE, branch: "main", files: [] });
  engine.handlers["code_pr.status"] = (_params, { answer }) =>
    answer({
      status: "no_pr",
      branch: "main",
      default_base_branch: "main",
      repo: "esoteria-hq/atlas",
      pr: null,
      checks: [],
      threads: [],
      detail: null,
    });
  engine.seed("code-1", [["atlas", "Code thread ready."]], "Shortcut thread");
  engine.seed("code-2", [["atlas", "Split thread ready."]], "Split target");
  return engine;
}

function setPlatform(platform: "darwin" | "linux" | "win32") {
  const current = window.atlas;
  Object.defineProperty(window, "atlas", {
    configurable: true,
    writable: true,
    value: { ...current, platform },
  });
}

afterEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  act(() => {
    $recordingShortcut.set(false);
    resetCodeShortcuts();
  });
});

describe("code-shortcuts pure utilities", () => {
  it("normalizes valid combos, rejects bare keys and reserved system combos", () => {
    expect(normalizeCombo("shift+cmd+g")).toBe("Mod+Shift+G");
    expect(normalizeCombo("alt+j")).toBe("Alt+J");
    expect(normalizeCombo("ctrl+shift+1")).toBe("Ctrl+Shift+1");
    expect(normalizeCombo("Mod+Enter")).toBe("Mod+Enter");

    expect(normalizeCombo("G")).toBeNull();
    expect(normalizeCombo("Shift+G")).toBeNull();
    expect(normalizeCombo("Mod+Meta")).toBeNull();
    expect(normalizeCombo("Mod+Escape")).toBeNull();

    for (const reserved of ["Mod+Q", "Mod+C", "Mod+V", "Mod+X", "Mod+A", "Mod+Z", "Mod+/"]) {
      expect(isReservedCombo(reserved)).toBe(true);
      expect(normalizeCombo(reserved)).toBeNull();
    }
  });

  it("extracts combos from KeyboardEvent across macOS and Linux/Windows", () => {
    expect(
      comboFromKeyEvent(
        {
          key: "j",
          code: "KeyJ",
          metaKey: true,
          ctrlKey: false,
          altKey: false,
          shiftKey: false,
        },
        true,
      ),
    ).toBe("Mod+J");
    expect(
      comboFromKeyEvent(
        {
          key: "j",
          code: "KeyJ",
          metaKey: false,
          ctrlKey: true,
          altKey: false,
          shiftKey: false,
        },
        false,
      ),
    ).toBe("Mod+J");
    // macOS Option+G produces "©" in event.key; physical code keeps it legible.
    expect(
      comboFromKeyEvent(
        {
          key: "©",
          code: "KeyG",
          metaKey: false,
          ctrlKey: false,
          altKey: true,
          shiftKey: false,
        },
        true,
      ),
    ).toBe("Alt+G");
    // Bare modifier press or reserved combo returns null.
    expect(
      comboFromKeyEvent(
        {
          key: "Meta",
          code: "MetaLeft",
          metaKey: true,
          ctrlKey: false,
          altKey: false,
          shiftKey: false,
        },
        true,
      ),
    ).toBeNull();
    expect(
      comboFromKeyEvent(
        {
          key: "c",
          code: "KeyC",
          metaKey: true,
          ctrlKey: false,
          altKey: false,
          shiftKey: false,
        },
        true,
      ),
    ).toBeNull();
  });

  it("matches shortcuts with exact modifiers per platform and formats Keycap tokens", () => {
    const macCmdJ = {
      key: "j",
      code: "KeyJ",
      metaKey: true,
      ctrlKey: false,
      altKey: false,
      shiftKey: false,
    };
    const pcCtrlJ = {
      key: "j",
      code: "KeyJ",
      metaKey: false,
      ctrlKey: true,
      altKey: false,
      shiftKey: false,
    };
    expect(matchesShortcut(macCmdJ, "Mod+J", true)).toBe(true);
    expect(matchesShortcut(pcCtrlJ, "Mod+J", true)).toBe(false);
    expect(matchesShortcut(pcCtrlJ, "Mod+J", false)).toBe(true);
    expect(matchesShortcut(macCmdJ, "Mod+J", false)).toBe(false);
    expect(
      matchesShortcut(
        {
          key: "J",
          code: "KeyJ",
          metaKey: true,
          ctrlKey: false,
          altKey: false,
          shiftKey: true,
        },
        "Mod+J",
        true,
      ),
    ).toBe(false);

    expect(formatShortcutKeys("Mod+J", true)).toEqual(["⌘", "J"]);
    expect(formatShortcutKeys("Mod+J", false)).toEqual(["Ctrl", "J"]);
    expect(formatShortcutKeys("Mod+Shift+G", true)).toEqual(["⌘", "⇧", "G"]);
    expect(formatShortcutKeys("Mod+Shift+G", false)).toEqual(["Ctrl", "Shift", "G"]);
    expect(formatShortcutKeys("Alt+Shift+P", true)).toEqual(["⌥", "⇧", "P"]);
  });
});

describe("code-shortcuts store persistence and conflict checks", () => {
  it("persists valid changes, rejects conflicts, and resets cleanly", () => {
    expect(setCodeShortcut("toggleWorkspace", "alt+shift+j")).toEqual({
      ok: true,
      combo: "Alt+Shift+J",
    });
    expect($codeShortcuts.get().toggleWorkspace).toBe("Alt+Shift+J");
    expect(JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "{}")).toMatchObject({
      toggleWorkspace: "Alt+Shift+J",
    });

    // Conflict with another action is refused without mutating state.
    expect(setCodeShortcut("focusChanges", "Alt+Shift+J")).toEqual({
      ok: false,
      reason: "conflict",
      conflictWith: "toggleWorkspace",
    });
    expect($codeShortcuts.get().focusChanges).toBe(DEFAULT_CODE_SHORTCUTS.focusChanges);

    // Reserved combo is refused cleanly.
    expect(setCodeShortcut("focusPr", "Mod+Q")).toEqual({
      ok: false,
      reason: "reserved",
    });

    // Single reset restores default and clears storage when all match defaults.
    expect(resetCodeShortcut("toggleWorkspace")).toEqual({
      ok: true,
      combo: DEFAULT_CODE_SHORTCUTS.toggleWorkspace,
    });
    expect(localStorage.getItem(STORAGE_KEY)).toBeNull();
  });

  it("recovers cleanly from corrupt, invalid, or colliding stored JSON", () => {
    localStorage.setItem(STORAGE_KEY, "{broken json");
    expect(reloadCodeShortcutsFromStorage()).toEqual(DEFAULT_CODE_SHORTCUTS);

    localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({ toggleWorkspace: "Alt+J", focusChanges: "Mod+Q" }),
    );
    expect(reloadCodeShortcutsFromStorage()).toEqual({
      ...DEFAULT_CODE_SHORTCUTS,
      toggleWorkspace: "Alt+J",
    });

    // Two actions pointing to the same combo in tampered storage fall back to defaults.
    localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({ toggleWorkspace: "Alt+J", focusChanges: "Alt+J" }),
    );
    expect(reloadCodeShortcutsFromStorage()).toEqual(DEFAULT_CODE_SHORTCUTS);
  });
});

describe("useCodeShortcuts hook", () => {
  function Harness({ enabled, onToggle }: { enabled: boolean; onToggle: () => boolean }) {
    useCodeShortcuts({ toggleWorkspace: onToggle }, enabled);
    return null;
  }

  it("dispatches when enabled, honors live store updates, and pauses while recording or composing", () => {
    setPlatform("darwin");
    const onToggle = vi.fn(() => true);
    const { rerender } = render(<Harness enabled onToggle={onToggle} />);

    fireEvent.keyDown(window, { key: "j", metaKey: true });
    expect(onToggle).toHaveBeenCalledTimes(1);

    // Paused while shortcut recorder is active.
    $recordingShortcut.set(true);
    fireEvent.keyDown(window, { key: "j", metaKey: true });
    expect(onToggle).toHaveBeenCalledTimes(1);
    $recordingShortcut.set(false);

    // Ignored during IME composition or already-prevented events.
    fireEvent.keyDown(window, { key: "j", metaKey: true, isComposing: true });
    expect(onToggle).toHaveBeenCalledTimes(1);

    // Picks up newly bound shortcut immediately.
    act(() => {
      setCodeShortcut("toggleWorkspace", "Alt+Shift+J");
    });
    fireEvent.keyDown(window, { key: "j", metaKey: true });
    expect(onToggle).toHaveBeenCalledTimes(1);
    fireEvent.keyDown(window, { key: "J", altKey: true, shiftKey: true });
    expect(onToggle).toHaveBeenCalledTimes(2);

    // Disabled when enabled=false.
    rerender(<Harness enabled={false} onToggle={onToggle} />);
    fireEvent.keyDown(window, { key: "J", altKey: true, shiftKey: true });
    expect(onToggle).toHaveBeenCalledTimes(2);
  });
});

describe("ShortcutsModal editable Code & Workspace section", () => {
  it("lists all 6 shortcuts, records custom bindings, surfaces conflicts, cancels on Esc, and resets", async () => {
    setPlatform("darwin");
    const onClose = vi.fn();
    const user = userEvent.setup();
    render(<ShortcutsModal open onClose={onClose} />);

    const section = screen.getByRole("region", {
      name: "Code & Workspace shortcuts",
    });
    for (const entry of CODE_SHORTCUT_ACTIONS) {
      expect(within(section).getByText(entry.label)).toBeInTheDocument();
    }
    expect(within(section).queryByRole("button", { name: "Reset defaults" })).toBeNull();

    // Enter recording mode on Toggle workspace panel.
    await user.click(
      within(section).getByRole("button", {
        name: "Edit Toggle workspace panel",
      }),
    );
    expect(within(section).getByText("Press keys…")).toBeInTheDocument();
    expect($recordingShortcut.get()).toBe(true);

    // Pressing a bare modifier keeps recording.
    fireEvent.keyDown(window, { key: "Meta", metaKey: true });
    expect(within(section).getByText("Press keys…")).toBeInTheDocument();

    // Missing modifier shows inline guidance.
    fireEvent.keyDown(window, { key: "k" });
    expect(within(section).getByRole("status")).toHaveTextContent("Include ⌘, Option, or Ctrl");

    // Reserved system combo shows inline message.
    fireEvent.keyDown(window, { key: "c", metaKey: true });
    expect(within(section).getByRole("status")).toHaveTextContent("That shortcut is reserved");

    // Conflicting combo with Open Changes tab shows conflict without mutating.
    fireEvent.keyDown(window, { key: "G", metaKey: true, shiftKey: true });
    expect(within(section).getByRole("status")).toHaveTextContent(
      "Already used by Open Changes tab.",
    );
    expect($codeShortcuts.get().toggleWorkspace).toBe("Mod+J");

    // Esc cancels recording without closing the modal.
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
    expect(within(section).queryByText("Press keys…")).toBeNull();
    expect($recordingShortcut.get()).toBe(false);

    // Record a valid custom shortcut and verify persistence + Reset defaults button.
    await user.click(
      within(section).getByRole("button", {
        name: "Edit Toggle workspace panel",
      }),
    );
    fireEvent.keyDown(window, { key: "J", altKey: true, shiftKey: true });
    expect($codeShortcuts.get().toggleWorkspace).toBe("Alt+Shift+J");
    expect(within(section).queryByText("Press keys…")).toBeNull();
    const toggleRow = section.querySelector<HTMLElement>(
      '[data-shortcut-action="toggleWorkspace"]',
    );
    expect(toggleRow).toHaveTextContent("⌥⇧J");

    const resetBtn = within(section).getByRole("button", {
      name: "Reset defaults",
    });
    await user.click(resetBtn);
    expect($codeShortcuts.get()).toEqual(DEFAULT_CODE_SHORTCUTS);
    expect(within(section).queryByRole("button", { name: "Reset defaults" })).toBeNull();
  });

  it("shows the actual Toggle sidebar shortcut per platform", () => {
    setPlatform("darwin");
    const macRender = render(<ShortcutsModal open onClose={() => {}} />);
    const macRow = screen.getByText("Toggle sidebar").closest("li");
    expect(macRow).toHaveTextContent("Toggle sidebar⌃⌘S");
    macRender.unmount();

    setPlatform("linux");
    render(<ShortcutsModal open onClose={() => {}} />);
    const linuxRow = screen.getByText("Toggle sidebar").closest("li");
    expect(linuxRow).toHaveTextContent("Toggle sidebarCtrlB");
  });
});

describe("SessionPage live custom Code shortcuts", () => {
  it("dispatches workspace tab, toggle, custom-rebound, and closeSplit shortcuts in Code sessions", async () => {
    const engine = makeCodeEngine();
    const { user } = await openSessionPage(engine);
    const rail = screen.getByRole("navigation", { name: "Atlas" });
    await user.click(within(rail).getByRole("button", { name: "Code" }));
    await user.click(await screen.findByRole("button", { name: "Shortcut thread" }));
    const log = await screen.findByRole("log", { name: "Messages" });
    await within(log).findByText("Code thread ready.");

    // Mod+Shift+G opens workspace panel on Changes tab.
    fireEvent.keyDown(window, { key: "G", metaKey: true, shiftKey: true });
    const paneTabs = await screen.findByRole("tablist", {
      name: "Code workspace",
    });
    expect(within(paneTabs).getByRole("tab", { name: /Changes/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );

    // Mod+Shift+P switches to PR tab.
    fireEvent.keyDown(window, { key: "P", metaKey: true, shiftKey: true });
    await waitFor(() =>
      expect(within(paneTabs).getByRole("tab", { name: /PR/ })).toHaveAttribute(
        "aria-selected",
        "true",
      ),
    );

    // Mod+Shift+T switches to Terminal tab.
    fireEvent.keyDown(window, { key: "T", metaKey: true, shiftKey: true });
    await waitFor(() =>
      expect(within(paneTabs).getByRole("tab", { name: "Terminal" })).toHaveAttribute(
        "aria-selected",
        "true",
      ),
    );

    // Mod+Shift+B switches to Browser tab.
    fireEvent.keyDown(window, { key: "B", metaKey: true, shiftKey: true });
    await waitFor(() =>
      expect(within(paneTabs).getByRole("tab", { name: "Browser" })).toHaveAttribute(
        "aria-selected",
        "true",
      ),
    );

    // Mod+J closes workspace panel, then reopens it on Browser (the remembered tab).
    fireEvent.keyDown(window, { key: "j", metaKey: true });
    await waitFor(() =>
      expect(screen.queryByRole("tablist", { name: "Code workspace" })).toBeNull(),
    );
    fireEvent.keyDown(window, { key: "j", metaKey: true });
    const reopenedTabs = await screen.findByRole("tablist", {
      name: "Code workspace",
    });
    expect(within(reopenedTabs).getByRole("tab", { name: "Browser" })).toHaveAttribute(
      "aria-selected",
      "true",
    );

    // Close workspace, open split view, and close split with Mod+Shift+W.
    fireEvent.keyDown(window, { key: "j", metaKey: true });
    await waitFor(() =>
      expect(screen.queryByRole("tablist", { name: "Code workspace" })).toBeNull(),
    );
    await user.click(await screen.findByRole("button", { name: "Open Split target in split" }));
    expect(
      await screen.findByRole("region", { name: "Split thread: Split target" }),
    ).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "W", metaKey: true, shiftKey: true });
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "Split thread: Split target" })).toBeNull(),
    );

    // Customize via ShortcutsModal (⌘/) and confirm recording does not trigger workspace.
    fireEvent.keyDown(window, { key: "/", metaKey: true });
    const dialog = await screen.findByRole("dialog", {
      name: "Keyboard shortcuts",
    });
    await user.click(within(dialog).getByRole("button", { name: "Edit Open Changes tab" }));
    fireEvent.keyDown(window, { key: "L", altKey: true, shiftKey: true });
    expect($codeShortcuts.get().focusChanges).toBe("Alt+Shift+L");
    expect(screen.queryByRole("tablist", { name: "Code workspace" })).toBeNull();
    await user.click(within(dialog).getByRole("button", { name: "Close" }));

    fireEvent.keyDown(window, { key: "L", altKey: true, shiftKey: true });
    const customTabs = await screen.findByRole("tablist", {
      name: "Code workspace",
    });
    expect(within(customTabs).getByRole("tab", { name: /Changes/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("dispatches Ctrl-based Code shortcuts on Linux/Windows", async () => {
    const engine = makeCodeEngine();
    const { user } = await openMainWindow({ engine, platform: "linux" });
    const rail = screen.getByRole("navigation", { name: "Atlas" });
    await user.click(within(rail).getByRole("button", { name: "Code" }));
    await user.click(await screen.findByRole("button", { name: "Shortcut thread" }));
    const log = await screen.findByRole("log", { name: "Messages" });
    await within(log).findByText("Code thread ready.");

    fireEvent.keyDown(window, { key: "P", ctrlKey: true, shiftKey: true });
    const paneTabs = await screen.findByRole("tablist", {
      name: "Code workspace",
    });
    expect(within(paneTabs).getByRole("tab", { name: /PR/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );

    fireEvent.keyDown(window, { key: "j", ctrlKey: true });
    await waitFor(() =>
      expect(screen.queryByRole("tablist", { name: "Code workspace" })).toBeNull(),
    );
  });

  it("does not dispatch Code shortcuts in standard non-Code chat sessions", async () => {
    const engine = new FakeEngine();
    await openSessionPage(engine);

    fireEvent.keyDown(window, { key: "G", metaKey: true, shiftKey: true });
    fireEvent.keyDown(window, { key: "j", metaKey: true });
    expect(screen.queryByRole("tablist", { name: "Code workspace" })).toBeNull();
  });
});
