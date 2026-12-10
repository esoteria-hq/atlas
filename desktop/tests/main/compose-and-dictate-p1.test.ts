// Dictate and Compose P1 regressions (D1-D6).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FINAL_TEXT_WITHIN_MS } from "../../src/contract/generated";
import { isNeverLookCapture, onlyTheName } from "../../src/main/compose/never-look";
import { TakeController } from "../../src/main/dictate/take";
import { voiceOpener } from "../../src/main/dictate/voice";
import { OUT_OF_REACH } from "../../src/shared/reach";
import type { CapsuleView } from "../../src/preload/bridge";
import { composeHarness } from "./compose-harness";
import { FakeCapsule, FakeClipboard, FakeEscape, FakeHelper } from "./take-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);
const WIN_NATIVE = join(__dirname, "../../native/windows");
const readWin = (file: string) => readFileSync(join(WIN_NATIVE, file), "utf8");

class HangingServerSocket {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSED = 3;
  static opened: HangingServerSocket[] = [];
  readyState = HangingServerSocket.CONNECTING;
  binaryType = "blob";
  closed = false;
  onopen: (() => void) | null = null;
  onmessage: ((message: { data: unknown }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(readonly url: string) {
    HangingServerSocket.opened.push(this);
    queueMicrotask(() => {
      this.readyState = HangingServerSocket.OPEN;
      this.onopen?.();
    });
  }

  send(_frame: unknown): void {}

  close(): void {
    this.closed = true;
    this.readyState = HangingServerSocket.CLOSED;
    this.onclose?.();
  }

  says(text: string): void {
    this.onmessage?.({ data: text });
  }
}

describe("D1: secure_input and Windows private-window capture privacy", () => {
  it("treats secure_input as a never-look capture and strips title, url, selection, and image", () => {
    const capture = {
      app: "Google Chrome",
      page: {
        title: "Bank Login - Secret",
        url: "https://example.com/login",
        selection: "my-password-hint",
      },
      targets: { insert: "win-target", selection: "win-sel" },
      picture: { kind: "none" as const, reason: "secure_input" },
    };

    expect(isNeverLookCapture(capture)).toBe(true);
    expect(onlyTheName(capture)).toEqual({
      app: "Google Chrome",
      picture: { kind: "none", reason: "secure_input" },
    });
  });

  it("Windows Capture.cs checks FocusIsPassword and private browser windows before reading title/url", () => {
    const captureCs = readWin("Capture.cs");
    const passwordPos = captureCs.indexOf("FocusIsPassword()");
    const titlePos = captureCs.indexOf('reply["title"]');
    expect(passwordPos).toBeGreaterThan(-1);
    expect(titlePos).toBeGreaterThan(-1);
    expect(passwordPos).toBeLessThan(titlePos);
    expect(captureCs).toContain("TitlesPrivate");
    expect(captureCs).toContain("BrowserPage.Scan");
    expect(captureCs).toContain('"private_window"');
  });
});

describe("D2: Windows KeyTap reconciles stale modifier bits against GetAsyncKeyState", () => {
  it("KeyTap.cs reconciles modifier bits using Win32.GetAsyncKeyState", () => {
    const keyTapCs = readWin("KeyTap.cs");
    expect(keyTapCs).toContain("GetAsyncKeyState");
    expect(keyTapCs).toContain("ReconcileModifiers");
  });
});

describe("D3: Compose Tab insertion target on Windows and Linux", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("on Linux without a native target, answers are not insertable and Tab stays free", async () => {
    const compose = composeHarness({ platform: "linux" });
    compose.helper.capture = { app: "Firefox" };
    compose.voice.final = async () => "write a quick reply";
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.handle({ kind: "finish" });
    await settle();
    compose.engine.answer("Sounds good.");

    const view = compose.capsule.view as Extract<CapsuleView, { kind: "answer" }>;
    expect(view.insertable).toBe(false);
    expect(compose.tab.armed).toBe(false);
  });

  it("on Windows with a captured target, Tab inserts directly instead of copying", async () => {
    const compose = composeHarness({ platform: "win32" });
    compose.helper.capture = { app: "Notepad", targets: { insert: "win-target-1" } };
    compose.helper.apps = ["Notepad"];
    compose.voice.final = async () => "write a quick reply";
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.handle({ kind: "finish" });
    await settle();
    compose.engine.answer("Sounds good.");

    const view = compose.capsule.view as Extract<CapsuleView, { kind: "answer" }>;
    expect(view.insertable).toBe(true);
    compose.tab.press();
    await settle();

    expect(compose.helper.inserted).toEqual(["Sounds good."]);
    expect(compose.clipboard.written).toEqual([]);
  });

  it("Windows native helper emits target in Capture.cs and validates target in Typing.cs and Program.cs", () => {
    const captureCs = readWin("Capture.cs");
    const typingCs = readWin("Typing.cs");
    const programCs = readWin("Program.cs");
    expect(captureCs).toContain('reply["target"]');
    expect(typingCs).toContain("target_changed");
    expect(programCs).toContain('request["target"]');
  });
});

describe("D4: Windows deferred browser selection copy avoids Ctrl+Alt+Shift+C", () => {
  it("Capture.cs skips CopySelection while modifiers are held, emits selection_target, and Program.cs handles capture-selection", () => {
    const captureCs = readWin("Capture.cs");
    const programCs = readWin("Program.cs");
    expect(captureCs).toContain("ModifiersHeld");
    expect(captureCs).toContain('reply["selection_target"]');
    expect(programCs).toContain('"capture-selection"');
  });
});

describe("D5: Compose double-press while transcribing preserves Press 1 context", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("ignores a second prepare press while Press 1 is transcribing", async () => {
    const compose = composeHarness({ platform: "darwin" });
    let finishFirst: (text: string) => void = () => undefined;
    compose.voice.final = () =>
      new Promise<string>((resolve) => {
        finishFirst = resolve;
      });
    compose.helper.capture = {
      app: "Google Chrome",
      page: {
        title: "Original Pricing Doc",
        url: "https://docs.example.com/pricing",
        selection: "Q4 pricing tier",
      },
      targets: { insert: "target-1" },
      picture: { kind: "image", image: { media_type: "image/jpeg", data: "/9j/ORIGINAL" } },
    };

    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.handle({ kind: "finish" });
    await settle();
    expect(compose.controller.state).toBe("finishing");

    // User switches app / double-taps Compose while Press 1 is still transcribing.
    compose.helper.capture = {
      app: "Finder",
      page: { title: "Desktop" },
      targets: { insert: "target-2" },
    };
    compose.controller.handle({ kind: "prepare" });
    await settle();

    finishFirst("summarize this pricing tier");
    await settle();

    expect(compose.engine.presses).toHaveLength(1);
    expect(compose.engine.presses[0]?.screen).toEqual({
      app: "Google Chrome",
      title: "Original Pricing Doc",
      url: "https://docs.example.com/pricing",
      selection: "Q4 pricing tier",
      image: { media_type: "image/jpeg", data: "/9j/ORIGINAL" },
      unseen: null,
    });
  });
});

describe("D6: 40s final timeout and transcribing disconnect never silently drop or truncate words", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    HangingServerSocket.opened = [];
    vi.stubGlobal("WebSocket", HangingServerSocket);
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it("SocketVoiceTake timeout calls onFailure(stt_unavailable) and closes the hung socket", async () => {
    const failures: string[] = [];
    const take = voiceOpener(() => ({ serverUrl: "https://atlas.example", token: "tok" }))(
      { takeId: "take-timeout", app: "Notes" },
      {
        onPartial: () => undefined,
        onFailure: (code) => failures.push(code),
      },
    );
    const socket = HangingServerSocket.opened.at(-1);
    if (!socket) throw new Error("expected voice socket");
    const stopped = take.stop();
    const expected = expect(stopped).rejects.toThrow("no final text in time");

    await vi.advanceTimersByTimeAsync(FINAL_TEXT_WITHIN_MS);
    await expected;

    expect(failures).toEqual(["stt_unavailable"]);
    expect(socket.closed).toBe(true);
  });

  it("Dictate triggers recovery instead of silently typing partial text when the voice socket times out", async () => {
    const helper = new FakeHelper();
    const capsule = new FakeCapsule();
    const clipboard = new FakeClipboard();
    const escape = new FakeEscape();
    const connection = { serverUrl: "https://atlas.example", token: "tok" };
    const controller = new TakeController({
      helper,
      capsule,
      connection: () => connection,
      openVoice: voiceOpener(() => connection),
      clipboard,
      escape,
      onTakeEnded: () => undefined,
      newTakeId: () => "take-timeout-dictate",
    });
    capsule.onCloseMic = (takeId) => controller.micEvent({ takeId, kind: "closed", drained: true });

    controller.handle({ kind: "prepare" });
    await settle();
    controller.handle({ kind: "begin", latched: false });
    controller.micEvent({ takeId: "take-timeout-dictate", kind: "live", echoCancelling: true });
    controller.micEvent({
      takeId: "take-timeout-dictate",
      kind: "audio",
      pcm: new Int16Array(500 * 16).fill(3000).buffer,
    });
    const socket = HangingServerSocket.opened.at(-1);
    if (!socket) throw new Error("expected voice socket");
    socket.says(JSON.stringify({ type: "transcript.partial", text: "Half a sentence" }));
    controller.handle({ kind: "finish" });
    await settle();

    await vi.advanceTimersByTimeAsync(FINAL_TEXT_WITHIN_MS);
    await settle();

    expect(helper.inserted).toEqual([]);
    expect(capsule.views.at(-1)).toMatchObject({
      kind: "answer",
      text: "Half a sentence",
      insertable: false,
      retry: "ready",
    });
  });

  it("Compose shows Atlas can't be reached when the voice socket disconnects during transcribing", async () => {
    const compose = composeHarness({ platform: "darwin" });
    let rejectStop: (error: Error) => void = () => undefined;
    compose.voice.final = () =>
      new Promise<string>((_resolve, reject) => {
        rejectStop = reject;
      });

    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.handle({ kind: "finish" });
    await settle();

    compose.voice.handlers?.onFailure("disconnected");
    rejectStop(new Error("disconnected"));
    await settle();

    expect(compose.engine.presses).toEqual([]);
    expect(compose.capsule.view).toEqual({ kind: "notice", text: OUT_OF_REACH });
  });
});
