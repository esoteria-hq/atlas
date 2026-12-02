// A click on the capsule leaves the app the user was in at the front
// (.scratch/capsule-click-activates-atlas/issues/01-a-click-on-the-sheet-makes-atlas-the-active-app.md).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CapsuleFront } from "../../src/main/capsule-front";
import { HelperClient } from "../../src/main/helper/client";
import { Helper } from "../../src/main/helper/commands";
import type { CapsuleAction } from "../../src/preload/bridge";
import { FakeHelperChild } from "./fake-helper";

const ATLAS = 4242;
const TEXT_EDIT = 501;
const BROWSER = 777;

/** A Mac whose front app is `front`, answering the helper's `frontmost` and `activate` as macOS
 * would, with Atlas's windows focused or not. */
function aMac(atFirst: number) {
  const child = new FakeHelperChild();
  const mac = { front: atFirst, focused: false, activated: [] as number[] };
  let answered = 0;
  const answerAll = () => {
    while (answered < child.requests.length) {
      const request = child.requests[answered++];
      if (request?.["cmd"] === "frontmost") child.reply({ ok: true, app: "App", pid: mac.front });
      else if (request?.["cmd"] === "activate" && typeof request["pid"] === "number") {
        mac.activated.push(request["pid"]);
        mac.front = request["pid"];
        child.reply({ ok: true });
      } else child.reply({ ok: false, error: "unknown_command" });
    }
  };
  const write = child.stdin.write;
  child.stdin.write = (chunk: string) => {
    write(chunk);
    queueMicrotask(answerAll);
  };
  const client = new HelperClient({ spawn: () => child, onKeyEvent: () => undefined });
  client.start();
  const front = new CapsuleFront({
    helper: new Helper(client),
    atlasPid: ATLAS,
    atlasFocused: () => mac.focused,
  });
  const did = async (action: CapsuleAction) => {
    front.heard(action);
    await vi.advanceTimersByTimeAsync(0);
  };
  const click = async () => {
    await did({ kind: "pointer-down" });
    await vi.advanceTimersByTimeAsync(80);
    await did({ kind: "pointer-up" });
  };
  const later = (ms: number) => vi.advanceTimersByTimeAsync(ms);
  return { mac, front, did, click, later };
}

describe("a click on the capsule over another app", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("gives the front back to the app the user was in when the click makes Atlas the active app", async () => {
    const { mac, click, later } = aMac(TEXT_EDIT);

    await click();
    await later(40);
    mac.front = ATLAS;
    await later(1000);

    expect(mac.activated).toEqual([TEXT_EDIT]);
    expect(mac.front).toBe(TEXT_EDIT);
  });

  it("gives it back on a close of the sheet too, as the × is a key like any other", async () => {
    const { mac, click, did, later } = aMac(TEXT_EDIT);

    await click();
    await did({ kind: "close" });
    await later(5);
    mac.front = ATLAS;
    await later(1000);

    expect(mac.activated).toEqual([TEXT_EDIT]);
  });

  it("leaves Atlas in front when one of its windows has the keyboard", async () => {
    const { mac, click, later } = aMac(TEXT_EDIT);

    await click();
    await later(40);
    mac.front = ATLAS;
    mac.focused = true;
    await later(1000);

    expect(mac.activated).toEqual([]);
  });

  it("leaves Atlas in front when the key pressed opens Atlas's window", async () => {
    const opening: CapsuleAction[] = [
      { kind: "open-in-atlas" },
      { kind: "open-approvals", card: "card-1" },
      { kind: "connect" },
      { kind: "meeting-brief" },
    ];
    for (const action of opening) {
      const { mac, click, did, later } = aMac(TEXT_EDIT);

      await click();
      await did(action);
      await later(5);
      mac.front = ATLAS;
      await later(1000);

      expect(mac.activated, action.kind).toEqual([]);
    }
  });

  it("leaves the front alone when the click opened a link, which the browser comes forward for", async () => {
    const { mac, front, click, later } = aMac(TEXT_EDIT);

    await click();
    front.leaving();
    await later(5);
    mac.front = ATLAS;
    await later(1000);

    expect(mac.activated).toEqual([]);
  });

  it("leaves the front alone when another app comes to it first", async () => {
    const { mac, click, later } = aMac(TEXT_EDIT);

    await click();
    await later(30);
    mac.front = BROWSER;
    await later(60);
    mac.front = ATLAS;
    await later(1000);

    expect(mac.activated).toEqual([]);
  });

  it("does nothing when Atlas was already the front app at the press", async () => {
    const { mac, click, later } = aMac(ATLAS);

    await click();
    await later(1000);

    expect(mac.activated).toEqual([]);
  });

  it("stops watching once its time is up", async () => {
    const { mac, click, later } = aMac(TEXT_EDIT);

    await click();
    await later(1500);
    mac.front = ATLAS;
    await later(1000);

    expect(mac.activated).toEqual([]);
  });

  it("hands the front back once for one click", async () => {
    const { mac, click, later } = aMac(TEXT_EDIT);

    await click();
    await later(40);
    mac.front = ATLAS;
    await later(100);
    mac.front = ATLAS;
    await later(1000);

    expect(mac.activated).toEqual([TEXT_EDIT]);
  });

  it("does nothing on a release with no press, or when the helper can't answer", async () => {
    const { mac, did, later } = aMac(TEXT_EDIT);
    await did({ kind: "pointer-up" });
    mac.front = ATLAS;
    await later(1000);

    const child = new FakeHelperChild();
    const client = new HelperClient({ spawn: () => child, onKeyEvent: () => undefined });
    const front = new CapsuleFront({
      helper: new Helper(client),
      atlasPid: ATLAS,
      atlasFocused: () => false,
    });
    front.heard({ kind: "pointer-down" });
    front.heard({ kind: "pointer-up" });
    await later(1000);

    expect(mac.activated).toEqual([]);
    expect(child.requests).toEqual([]);
  });
});
