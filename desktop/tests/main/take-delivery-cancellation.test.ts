// A cancelled take cannot start another insertion, paste or clipboard effect after an awaited port.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { harness } from "./take-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);
beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

it.each(["frontmost", "snapshot", "rejected snapshot"])(
  "cancellation during delivery %s starts no further effects",
  async (stage) => {
    const take = harness();
    let finish: () => void = () => {};
    take.voice.final = async () => "Canceled words.";
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    if (stage === "frontmost")
      take.helper.frontmost = () =>
        new Promise((resolve) => {
          finish = () => resolve({ app: "Mail" });
        });
    else {
      take.helper.insertResult = "not_insertable";
      take.clipboard.snapshot = () =>
        new Promise((resolve, reject) => {
          finish = () =>
            stage === "snapshot"
              ? resolve({ text: "Original clipboard" })
              : reject(new Error("snapshot failed"));
        });
    }
    take.controller.handle({ kind: "finish" });
    await settle();
    take.controller.cancel();
    finish();
    await settle();
    if (stage === "frontmost") expect(take.helper.inserted).toEqual([]);
    expect(take.clipboard.written).toEqual([]);
    expect(take.helper.pastes).toBe(0);
    expect(take.controller.busy).toBe(false);
    expect(take.controller.recovering).toBe(false);
  },
);

it("gives the user's clipboard back when Escape comes after the paste went out", async () => {
  const take = harness();
  const own = take.clipboard.text;
  let pasted: () => void = () => {};
  take.voice.final = async () => "Words.";
  take.helper.insertResult = "not_insertable";
  take.helper.paste = () =>
    new Promise((resolve) => {
      pasted = () => resolve("pasted");
    });
  take.controller.handle({ kind: "prepare" });
  await settle();
  take.controller.handle({ kind: "begin", latched: false });
  take.controller.handle({ kind: "finish" });
  await settle();
  expect(take.clipboard.text).toBe("Words.");
  take.controller.cancel();
  pasted();
  await vi.advanceTimersByTimeAsync(2_000);
  expect(take.clipboard.text).toBe(own);
});
