// Multi-tab interactive PTY terminal powered by xterm.js and window.atlas.codePty.
import "@xterm/xterm/css/xterm.css";
import type { FitAddon as FitAddonType } from "@xterm/addon-fit";
import type { ITheme, Terminal as TerminalType } from "@xterm/xterm";
import { type ReactNode, useState } from "react";
import type { CodePtyBridge } from "../../../preload/edges/code-pty";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { type Cancel, nextFrame } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { focusFree } from "../shell/keep-place";
import type { CodeTerminalPreset } from "../../store/code-presets";
import { extractLocalhostUrl } from "./CodeBrowserTab";
import { CodeTerminalPresets } from "./CodeTerminalPresets";

interface PtyTabItem {
  readonly id: string;
  readonly label: string;
  readonly generation: number;
  readonly initialCommand?: string;
}

type PtyTabStatus =
  | { kind: "starting" }
  | { kind: "running"; shellName: string }
  | { kind: "exited"; exitCode: number | null }
  | { kind: "error"; message: string };

const FALLBACK_MONO =
  'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace';

function skipAnsiEscape(input: string, start: number): number {
  const next = input.charCodeAt(start + 1);
  if (next === 91) {
    let cursor = start + 2;
    while (cursor < input.length) {
      const code = input.charCodeAt(cursor);
      cursor += 1;
      if (code >= 64 && code <= 126) break;
    }
    return cursor;
  }
  if (next === 93) {
    let cursor = start + 2;
    while (cursor < input.length) {
      const code = input.charCodeAt(cursor);
      if (code === 7) return cursor + 1;
      if (code === 27 && input.charCodeAt(cursor + 1) === 92) return cursor + 2;
      cursor += 1;
    }
    return cursor;
  }
  return start + 1;
}

/** Removes ANSI CSI and OSC escape sequences so localhost URLs in colored output still match. */
function stripAnsi(input: string): string {
  let out = "";
  let i = 0;
  while (i < input.length) {
    if (input.charCodeAt(i) === 27) {
      i = skipAnsiEscape(input, i);
      continue;
    }
    out += input[i] ?? "";
    i += 1;
  }
  return out;
}

function readTerminalTheme(): ITheme {
  if (typeof document === "undefined") return {};
  const styles = getComputedStyle(document.documentElement);
  const token = (name: string) => styles.getPropertyValue(name).trim();
  const background = token("--color-paper-2");
  const foreground = token("--color-ink");
  const selectionBackground = token("--color-hair");
  return {
    ...(background ? { background, cursorAccent: background } : {}),
    ...(foreground ? { foreground, cursor: foreground } : {}),
    ...(selectionBackground ? { selectionBackground } : {}),
  };
}

function readTerminalFontFamily(): string {
  if (typeof document === "undefined") return FALLBACK_MONO;
  const mono = getComputedStyle(document.documentElement).getPropertyValue("--font-mono").trim();
  return mono || FALLBACK_MONO;
}

function shellBasename(shellPath: string): string {
  const parts = shellPath.split(/[\\/]+/).filter(Boolean);
  return parts.at(-1) ?? shellPath;
}

type PtyPaneHandles = readonly [
  attach: (host: HTMLDivElement | null) => (() => void) | undefined,
  focus: () => void,
];

function createPtyPaneController({
  bridge,
  cwd,
  initialCommand,
  onStatus,
  onDetectedUrl,
}: {
  bridge: CodePtyBridge;
  cwd: string;
  initialCommand?: string;
  onStatus: (next: PtyTabStatus) => void;
  onDetectedUrl: (url: string) => void;
}): PtyPaneHandles {
  let term: TerminalType | null = null;
  let fitAddon: FitAddonType | null = null;
  let hostEl: HTMLDivElement | null = null;
  let ptyId: string | null = null;
  let lastCols = 0;
  let lastRows = 0;

  const syncSize = () => {
    if (!term || !fitAddon || !hostEl) return;
    if (hostEl.clientWidth === 0 || hostEl.clientHeight === 0) return;
    try {
      fitAddon.fit();
    } catch {
      return;
    }
    if (ptyId && (term.cols !== lastCols || term.rows !== lastRows)) {
      lastCols = term.cols;
      lastRows = term.rows;
      bridge.resize(ptyId, term.cols, term.rows);
    }
  };

  const attach = (host: HTMLDivElement | null): (() => void) | undefined => {
    if (!host) return undefined;
    hostEl = host;
    let disposed = false;
    let cancelFitFrame: Cancel | null = null;
    let resizeObserver: ResizeObserver | null = null;
    let themeObserver: MutationObserver | null = null;
    let inputDispose: (() => void) | null = null;
    let offData: (() => void) | null = null;
    let offExit: (() => void) | null = null;

    const scheduleFit = () => {
      cancelFitFrame?.();
      cancelFitFrame = nextFrame(() => {
        cancelFitFrame = null;
        if (!disposed) syncSize();
      });
    };

    const start = async () => {
      const [{ Terminal }, { FitAddon }] = await Promise.all([
        import("@xterm/xterm"),
        import("@xterm/addon-fit"),
      ]);
      if (disposed) return;

      const terminal = new Terminal({
        cursorBlink: true,
        fontFamily: readTerminalFontFamily(),
        fontSize: 12,
        lineHeight: 1.35,
        scrollback: 5_000,
        theme: readTerminalTheme(),
      });
      const fit = new FitAddon();
      terminal.loadAddon(fit);
      terminal.open(host);
      term = terminal;
      fitAddon = fit;

      syncSize();
      lastCols = terminal.cols;
      lastRows = terminal.rows;

      resizeObserver =
        typeof ResizeObserver === "function" ? new ResizeObserver(scheduleFit) : null;
      resizeObserver?.observe(host);

      themeObserver =
        typeof MutationObserver === "function"
          ? new MutationObserver(() => {
              if (!disposed) terminal.options.theme = readTerminalTheme();
            })
          : null;
      if (themeObserver && typeof document !== "undefined") {
        themeObserver.observe(document.documentElement, {
          attributes: true,
          attributeFilter: ["data-theme", "data-theme-variant"],
        });
      }

      const disposable = terminal.onData((data) => {
        if (!disposed && ptyId) bridge.write(ptyId, data);
      });
      inputDispose = () => disposable.dispose();

      offData = bridge.onData((event) => {
        if (disposed || !ptyId || event.ptyId !== ptyId) return;
        terminal.write(event.data);
        const url = extractLocalhostUrl(stripAnsi(event.data));
        if (url) onDetectedUrl(url);
      });

      offExit = bridge.onExit((event) => {
        if (disposed || !ptyId || event.ptyId !== ptyId) return;
        ptyId = null;
        onStatus({ kind: "exited", exitCode: event.exitCode });
      });

      const result = await bridge.create({ cwd, cols: terminal.cols, rows: terminal.rows });
      if (disposed) {
        if (result.ok) void bridge.kill(result.ptyId);
        return;
      }
      if (!result.ok) {
        onStatus({ kind: "error", message: result.error });
        return;
      }
      ptyId = result.ptyId;
      lastCols = terminal.cols;
      lastRows = terminal.rows;
      onStatus({ kind: "running", shellName: shellBasename(result.shell) });
      if (initialCommand) bridge.write(result.ptyId, `${initialCommand}\r`);
      scheduleFit();
      if (focusFree(host.closest("main"))) terminal.focus();
    };

    void start().catch((error: unknown) => {
      if (disposed) return;
      const message =
        error instanceof Error && error.message
          ? error.message
          : "Atlas couldn't start the interactive terminal.";
      onStatus({ kind: "error", message });
    });

    return () => {
      disposed = true;
      cancelFitFrame?.();
      resizeObserver?.disconnect();
      themeObserver?.disconnect();
      inputDispose?.();
      offData?.();
      offExit?.();
      const activePtyId = ptyId;
      ptyId = null;
      const currentTerm = term;
      term = null;
      fitAddon = null;
      hostEl = null;
      currentTerm?.dispose();
      if (activePtyId) void bridge.kill(activePtyId);
    };
  };

  const focus = () => {
    syncSize();
    term?.focus();
  };

  return [attach, focus] as const;
}

function PtyPane({
  bridge,
  cwd,
  initialCommand,
  active,
  onRestart,
  onOpenAgentLog,
  onDetectedUrl,
}: {
  bridge: CodePtyBridge;
  cwd: string;
  initialCommand?: string;
  active: boolean;
  onRestart: () => void;
  onOpenAgentLog: () => void;
  onDetectedUrl: (url: string) => void;
}): ReactNode {
  const [status, setStatus] = useState<PtyTabStatus>({ kind: "starting" });
  const [[attach, focus]] = useState(() =>
    createPtyPaneController({
      bridge,
      cwd,
      ...(initialCommand ? { initialCommand } : {}),
      onStatus: setStatus,
      onDetectedUrl,
    }),
  );

  return (
    <div className={cn("min-h-0 flex-1 flex-col", active ? "flex" : "hidden")}>
      {status.kind === "error" ? (
        <div className="flex min-h-0 flex-1 flex-col items-start justify-center gap-3 p-sheet">
          <p role="alert" className="m-0 text-meta text-ink-2">
            {status.message}
          </p>
          <div className="flex items-center gap-2">
            <Button type="button" variant="quiet" size="sm" onClick={onRestart}>
              Retry
            </Button>
            <Button type="button" variant="ghost" size="sm" onClick={onOpenAgentLog}>
              Open agent log
            </Button>
          </div>
        </div>
      ) : (
        <div
          data-code=""
          className="relative min-h-0 flex-1 overflow-hidden bg-paper-2 px-2 py-1.5"
          onClick={focus}
        >
          <div ref={attach} className="h-full w-full" />
        </div>
      )}
      {status.kind === "exited" && (
        <div className="flex flex-none items-center justify-between gap-2 border-t border-hair bg-paper px-3 py-1.5 text-faint text-ink-3">
          <span>
            {status.exitCode === null
              ? "Process exited."
              : `Process exited (code ${status.exitCode}).`}
          </span>
          <Button type="button" variant="quiet" size="sm" onClick={onRestart}>
            Restart
          </Button>
        </div>
      )}
    </div>
  );
}

/** Multi-tab interactive terminal view scoped to one Atlas Code workspace session. */
export function CodePtyTerminal({
  bridge,
  workspaceRoot,
  headerRight,
  detectedUrl,
  onOpenBrowser,
  onDetectedUrl,
  onOpenAgentLog,
}: {
  bridge: CodePtyBridge;
  /** Canonical workspace root, or null while the workspace status is still loading. */
  workspaceRoot: string | null;
  headerRight?: ReactNode;
  detectedUrl: string | null;
  onOpenBrowser: (url: string) => void;
  onDetectedUrl: (url: string) => void;
  onOpenAgentLog: () => void;
}): ReactNode {
  const [tabs, setTabs] = useState<PtyTabItem[]>([
    { id: "tab-1", label: "Terminal 1", generation: 0 },
  ]);
  const [nextNumber, setNextNumber] = useState(2);
  const [activeId, setActiveId] = useState<string | null>("tab-1");

  const addTab = () => {
    const id = `tab-${nextNumber}`;
    const label = `Terminal ${nextNumber}`;
    setTabs((prev) => [...prev, { id, label, generation: 0 }]);
    setNextNumber((count) => count + 1);
    setActiveId(id);
  };

  const launchPreset = (preset: CodeTerminalPreset) => {
    const id = `tab-${nextNumber}`;
    setTabs((prev) => [
      ...prev,
      { id, label: preset.name, generation: 0, initialCommand: preset.command },
    ]);
    setNextNumber((count) => count + 1);
    setActiveId(id);
    if (preset.previewUrl) onDetectedUrl(preset.previewUrl);
  };

  const closeTab = (id: string) => {
    setTabs((prev) => {
      const index = prev.findIndex((item) => item.id === id);
      const next = prev.filter((item) => item.id !== id);
      if (activeId === id) {
        const replacement = next[index] ?? next[index - 1] ?? null;
        setActiveId(replacement?.id ?? null);
      }
      return next;
    });
  };

  const restartTab = (id: string) => {
    setTabs((prev) =>
      prev.map((item) => (item.id === id ? { ...item, generation: item.generation + 1 } : item)),
    );
  };

  return (
    <div data-code-pty-terminal="" className="flex min-h-0 flex-1 flex-col bg-paper">
      <div className="flex flex-none items-center gap-2 border-b border-hair bg-paper-2 px-2.5 py-1.5">
        <div className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto overflow-y-hidden [scrollbar-width:none]">
          <div role="tablist" aria-label="Terminals" className="flex flex-none items-center gap-1">
            {tabs.map((item) => {
              const selected = item.id === activeId;
              return (
                <div
                  key={item.id}
                  className={cn(
                    "inline-flex h-[26px] max-w-[160px] flex-none items-center rounded-md pr-0.5 transition-colors",
                    selected
                      ? "bg-paper text-ink shadow-[inset_0_0_0_1px_var(--color-hair)]"
                      : "text-ink-3 hover:bg-paper-3 hover:text-ink",
                  )}
                >
                  <button
                    data-raw="tab"
                    type="button"
                    role="tab"
                    aria-selected={selected}
                    onClick={() => setActiveId(item.id)}
                    className="min-w-0 truncate px-2 font-mono text-faint outline-none focus-visible:ring-2 focus-visible:ring-ink"
                  >
                    {item.label}
                  </button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-xs"
                    aria-label={`Close ${item.label}`}
                    title={`Close ${item.label}`}
                    onClick={() => closeTab(item.id)}
                  >
                    <Icon name="x" size="xs" />
                  </Button>
                </div>
              );
            })}
          </div>
        </div>
        <div className="flex flex-none items-center gap-1.5">
          <Button
            type="button"
            variant="ghost"
            size="icon-xs"
            aria-label="New terminal"
            title="New terminal"
            onClick={addTab}
          >
            <Icon name="plus" size="xs" />
          </Button>
          <CodeTerminalPresets
            workspaceRoot={workspaceRoot}
            disabled={workspaceRoot === null}
            onLaunch={launchPreset}
          />
          {headerRight}
        </div>
      </div>

      {workspaceRoot === null ? (
        <div className="flex min-h-0 flex-1 items-center justify-center p-sheet text-meta text-ink-3">
          Starting terminal...
        </div>
      ) : tabs.length === 0 ? (
        <div className="flex min-h-0 flex-1 flex-col items-center justify-center gap-3 p-sheet text-center">
          <Icon name="term" size="l" className="text-ink-3" />
          <p className="m-0 text-meta text-ink-3">No interactive terminals open.</p>
          <Button type="button" variant="quiet" size="sm" onClick={addTab}>
            <Icon name="plus" size="xs" />
            New terminal
          </Button>
        </div>
      ) : (
        tabs.map((item) => (
          <PtyPane
            key={`${item.id}:${item.generation}`}
            bridge={bridge}
            cwd={workspaceRoot}
            {...(item.initialCommand ? { initialCommand: item.initialCommand } : {})}
            active={item.id === activeId}
            onRestart={() => restartTab(item.id)}
            onOpenAgentLog={onOpenAgentLog}
            onDetectedUrl={onDetectedUrl}
          />
        ))
      )}

      {detectedUrl && (
        <div className="flex flex-none items-center gap-2 border-t border-hair bg-paper px-3 py-2 text-meta">
          <span aria-hidden="true" className="h-1.5 w-1.5 flex-none rounded-full bg-done" />
          <span className="min-w-0 flex-1 truncate text-ink-2">
            Dev server listening on{" "}
            <code className="font-mono text-faint text-ink">{detectedUrl}</code>
          </span>
          <Button variant="quiet" size="sm" onClick={() => onOpenBrowser(detectedUrl)}>
            Open Browser
          </Button>
        </div>
      )}
    </div>
  );
}
