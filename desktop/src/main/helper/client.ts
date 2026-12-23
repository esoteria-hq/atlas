// Talks to one atlas-helper process: JSON-lines requests, replies matched in order, key and focus
// events.
import { StringDecoder } from "node:string_decoder";
import { errorCode, isFiniteNumber, isRecord, readJson } from "../../shared/narrow";
import { doublingWait } from "../../shared/redial";
import type { FocusEvent, HelperReply, KeyEvent, ScreenInputEvent } from "./protocol";

/** The slice of a child process the client uses; Node's ChildProcess fits. */
export interface HelperChild {
  stdin: { write(chunk: string): unknown; end(): unknown } | null;
  stdout: { on(event: "data", listener: (chunk: Buffer | string) => void): unknown } | null;
  on(event: "exit" | "error", listener: (error?: unknown) => void): unknown;
  kill(): unknown;
}

export interface HelperClientOptions {
  spawn: () => HelperChild;
  onKeyEvent: (event: KeyEvent) => void;
  /** The focus events `watch-focus` turns on (Glances). */
  onFocusEvent?: (event: FocusEvent) => void;
  /** Physical mouse/keyboard events `watch-screen-input` turns on (Full-screen control). */
  onScreenInputEvent?: (event: ScreenInputEvent) => void;
  /** A helper that had spoken went: a key it held down will never come up. */
  onInterrupted?(): void;
  /** True on platforms without a native helper (Linux outside verify runs): never spawns or
   * retries. */
  unavailable?: boolean;
}

export type HelperRequest = { cmd: string } & Record<string, unknown>;

const REQUEST_TIMEOUT_MS = 5_000;
/** A permissions request that shows a prompt can hold the helper while the prompt is up. */
const PROMPT_TIMEOUT_MS = 120_000;
/** Past the helper's own 10 s for an app it opens to show its window (contract.md, Windows). */
const LAUNCH_TIMEOUT_MS = 12_000;
/** For a helper that hasn't said anything yet. The first start of a new Windows helper took
 * 3.8-26 s on a clean PC: Defender and Smart App Control check the new program, then it unpacks
 * itself. */
const STARTING_TIMEOUT_MS = 60_000;
const FIRST_RESTART_MS = 1_000;
const LONGEST_RESTART_MS = 30_000;

interface Pending {
  onReply: (reply: HelperReply) => void;
  timer: ReturnType<typeof setTimeout>;
}

/**
 * Keeps one helper running. A helper that exits fails every request it owed with
 * `helper_exited`, and one that isn't on this computer at all (or can't be run) with
 * `helper_missing`, as does every request until a helper runs; one that leaves a request
 * unanswered for 5 s (12 s for one that opens an app, two minutes for one that shows a permission
 * prompt, a minute for any sent before the helper first says something) is killed and fails them
 * with `helper_timeout` (replies carry no ids, so a late one would answer the wrong request).
 * Either way it is respawned after a backoff, and `keys` is armed again with the latest requested
 * chords, including a rollback requested while it was down; so is `watch-focus`, when it was last
 * turned on.
 */
export class HelperClient {
  private child: HelperChild | undefined;
  private pending: Pending[] = [];
  private buffered = "";
  private keysWanted: HelperRequest | null = null;
  private keysArmedNow = false;
  private keysSuspended = false;
  private focusWatched = false;
  private screenInputWatched = false;
  private restarts = 0;
  private stopped = false;
  private restartTimer: ReturnType<typeof setTimeout> | undefined;
  private missing = false;
  private heard = false;

  constructor(private readonly options: HelperClientOptions) {
    if (options.unavailable) this.missing = true;
  }

  start(): void {
    if (this.options.unavailable) {
      this.missing = true;
      return;
    }
    this.stopped = false;
    const child = this.options.spawn();
    this.child = child;
    this.buffered = "";
    this.heard = false;
    // A character's bytes can arrive in two reads.
    const utf8 = new StringDecoder("utf8");
    child.stdout?.on("data", (chunk) => {
      if (child !== this.child) return;
      this.missing = false;
      this.heard = true;
      this.read(utf8.write(chunk));
    });
    child.on("exit", () => this.retire(child, "helper_exited"));
    child.on("error", (error) =>
      this.retire(child, cannotRun(error) ? "helper_missing" : "helper_exited"),
    );
    if (this.keysSuspended) this.send({ cmd: "keys-suspend", on: true }, () => undefined);
    if (this.keysWanted) {
      this.send(this.keysWanted, (reply) => {
        this.keysArmedNow = reply.ok;
      });
    }
    if (this.focusWatched) this.send({ cmd: "watch-focus", on: true }, () => undefined);
    if (this.screenInputWatched)
      this.send({ cmd: "watch-screen-input", on: true }, () => undefined);
  }

  /** Whether `keys` is armed in a running helper: its tap hears the keys now. */
  get keysArmed(): boolean {
    return this.keysArmedNow;
  }

  stop(): void {
    this.stopped = true;
    clearTimeout(this.restartTimer);
    this.child?.stdin?.end();
  }

  /** Ends the running helper (it exits once its stdin closes) and starts a new one straight away,
   * its keys and focus watch armed again as after any exit. */
  restart(): void {
    const child = this.child;
    if (!child || this.stopped) return;
    this.restarts = 0;
    this.retire(child, "helper_exited", 0);
    child.stdin?.end();
  }

  request(request: HelperRequest): Promise<HelperReply> {
    if (request.cmd === "keys") this.keysWanted = request;
    if (request.cmd === "keys-suspend" && typeof request.on === "boolean")
      this.keysSuspended = request.on;
    if (request.cmd === "watch-focus" && typeof request.on === "boolean")
      this.focusWatched = request.on;
    if (request.cmd === "watch-screen-input" && typeof request.on === "boolean")
      this.screenInputWatched = request.on;
    return new Promise((resolve) =>
      this.send(request, (reply) => {
        if (reply.ok) this.restarts = 0;
        if (request.cmd === "keys" && reply.ok) {
          this.keysArmedNow = true;
        }
        resolve(reply);
      }),
    );
  }

  private send(request: HelperRequest, onReply: (reply: HelperReply) => void): void {
    const child = this.child;
    if (!child) {
      onReply({ ok: false, error: this.missing ? "helper_missing" : "helper_exited" });
      return;
    }
    const prompts =
      (request.cmd === "permissions" || request.cmd === "contacts-access") && request["request"];
    const launches = request.cmd === "app-resolve" && request["launch"];
    const asked = prompts ? PROMPT_TIMEOUT_MS : launches ? LAUNCH_TIMEOUT_MS : REQUEST_TIMEOUT_MS;
    const wait = this.heard ? asked : Math.max(asked, STARTING_TIMEOUT_MS);
    const timer = setTimeout(() => this.retire(child, "helper_timeout"), wait);
    this.pending.push({ onReply, timer });
    child.stdin?.write(JSON.stringify(request) + "\n");
  }

  private retire(
    child: HelperChild,
    error: "helper_exited" | "helper_timeout" | "helper_missing",
    delayMs?: number,
  ): void {
    if (child !== this.child) return;
    this.child = undefined;
    this.missing = error === "helper_missing";
    this.keysArmedNow = false;
    if (this.heard) this.options.onInterrupted?.();
    const owed = this.pending;
    this.pending = [];
    for (const { onReply, timer } of owed) {
      clearTimeout(timer);
      onReply({ ok: false, error });
    }
    if (error === "helper_timeout") child.kill();
    if (this.stopped) return;
    this.restarts += 1;
    const delay =
      delayMs ??
      doublingWait({
        failures: this.restarts,
        firstMs: FIRST_RESTART_MS,
        longestMs: LONGEST_RESTART_MS,
      });
    this.restartTimer = setTimeout(() => this.start(), delay);
  }

  private read(chunk: string): void {
    this.buffered += chunk;
    const lines = this.buffered.split("\n");
    this.buffered = lines.pop() ?? "";
    for (const line of lines) {
      const message = parse(line);
      if (message) this.message(message);
    }
  }

  private message(message: HelperReply | HelperEvent): void {
    if (isScreenInputEvent(message)) {
      this.options.onScreenInputEvent?.(message);
      return;
    }
    if (isFocusEvent(message)) {
      this.options.onFocusEvent?.(message);
      return;
    }
    if (isKeyEvent(message)) {
      this.options.onKeyEvent(message);
      return;
    }
    const next = this.pending.shift();
    if (!next) return;
    clearTimeout(next.timer);
    next.onReply(message);
  }
}

/** Node couldn't start the process: no file at the path, or one it may not run. */
export function cannotRun(error: unknown): boolean {
  const code = errorCode(error);
  return code === "ENOENT" || code === "EACCES";
}

type HelperEvent = KeyEvent | FocusEvent | ScreenInputEvent;

function isScreenInputEvent(message: HelperReply | HelperEvent): message is ScreenInputEvent {
  return !("ok" in message) && message.event === "screen.input";
}

function isFocusEvent(message: HelperReply | HelperEvent): message is FocusEvent {
  return (
    !("ok" in message) && typeof message.event === "string" && message.event.startsWith("focus.")
  );
}

function isKeyEvent(message: HelperReply | HelperEvent): message is KeyEvent {
  return "event" in message && !("ok" in message);
}

/** A JSON object line, or undefined for anything else (system frameworks log to stdout too). A
 * reply in another shape still answers its request, as a failure, so the next reply lines up. */
function parse(line: string): HelperReply | HelperEvent | undefined {
  const value = readJson(line);
  if (!isRecord(value)) return undefined;
  if ("event" in value && !("ok" in value))
    return screenInputEvent(value) ?? focusEvent(value) ?? keyEvent(value);
  if (value.ok === true) return { ...value, ok: true };
  return { ok: false, error: typeof value.error === "string" ? value.error : "helper_bad_reply" };
}

function keyEvent(line: Record<string, unknown>): KeyEvent | undefined {
  const { event, at_ns: atNs } = line;
  const at = isFiniteNumber(atNs) ? { atNs } : {};
  switch (event) {
    case "dictate.down":
    case "compose.down":
      return { event, ...at };
    case "dictate.taint":
    case "compose.taint":
      return { event };
    case "dictate.up":
    case "compose.up":
      return typeof line.clean === "boolean" ? { event, clean: line.clean, ...at } : undefined;
    case "click":
      return typeof line.x === "number" && typeof line.y === "number"
        ? { event, x: line.x, y: line.y }
        : undefined;
    default:
      return undefined;
  }
}

function screenInputEvent(line: Record<string, unknown>): ScreenInputEvent | undefined {
  if (line.event !== "screen.input") return undefined;
  const synthetic = line.synthetic === true ? true : undefined;
  if (line.kind === "watch_lost") return { event: "screen.input", kind: line.kind };
  if (line.kind === "scroll" || line.kind === "drag")
    return {
      event: "screen.input",
      kind: line.kind,
      ...(line.kind === "drag" && typeof line.x === "number" && typeof line.y === "number"
        ? { x: line.x, y: line.y }
        : {}),
      ...(synthetic ? { synthetic } : {}),
    };
  if (
    (line.kind === "move" || line.kind === "click" || line.kind === "mouse") &&
    typeof line.x === "number" &&
    typeof line.y === "number"
  ) {
    return {
      event: "screen.input",
      // Older helpers report both motion and clicks as "mouse". Yield on either.
      kind: line.kind === "mouse" ? "click" : line.kind,
      x: line.x,
      y: line.y,
      ...(synthetic ? { synthetic } : {}),
    };
  }
  if (line.kind === "key") {
    return {
      event: "screen.input",
      kind: "key",
      ...(typeof line.key === "string" ? { key: line.key } : {}),
      ...(synthetic ? { synthetic } : {}),
    };
  }
  return undefined;
}

function focusEvent(line: Record<string, unknown>): FocusEvent | undefined {
  const { event, pid, app, bundle_id: bundleId, title } = line;
  if (typeof pid !== "number") return undefined;
  switch (event) {
    case "focus.app":
      if (typeof app !== "string") return undefined;
      return { event, app, pid, ...(typeof bundleId === "string" ? { bundle_id: bundleId } : {}) };
    case "focus.window":
    case "focus.title":
      return { event, pid, ...(typeof title === "string" ? { title } : {}) };
    default:
      return undefined;
  }
}
