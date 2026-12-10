// A verify press over an expected app uses Compose's capture path without opening a microphone.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { composeHarness } from "./compose-harness";

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

it("captures the named front app and submits its context even when Atlas's page takes words", async () => {
  const compose = composeHarness();
  compose.atlasWindow.takes = true;
  compose.helper.capture.picture = {
    kind: "image",
    image: { media_type: "image/jpeg", data: "/9j/picture" },
    bounds: { x: 10, y: 20, width: 600, height: 400 },
  };
  const outcome = await compose.controller.said("What is on this window?", "Google Chrome");

  expect(outcome.went).toBe("press");
  expect(compose.engine.presses).toEqual([
    {
      instruction: "What is on this window?",
      screen: expect.objectContaining({
        app: "Google Chrome",
        title: "Pricing for Q4 - rowan@example.com - Gmail",
        image: { media_type: "image/jpeg", data: "/9j/picture" },
      }),
    },
  ]);
  expect(compose.capsule.mic).toEqual([]);
  expect(compose.rings).toEqual([{ x: 10, y: 20, width: 600, height: 400 }]);
});

it("refuses before capture when a different app is in front", async () => {
  const compose = composeHarness();
  compose.helper.apps = ["Notes"];

  await expect(compose.controller.said("What is here?", "Google Chrome")).rejects.toThrow(
    "Expected Google Chrome in front; found Notes",
  );
  expect(compose.helper.captures).toBe(0);
  expect(compose.engine.presses).toEqual([]);
});

it("refuses secure input before capture and submission", async () => {
  const compose = composeHarness();
  compose.helper.secureInput = true;

  const outcome = await compose.controller.said("What is here?", "Google Chrome");

  expect(outcome).toEqual({ went: "nothing", notice: "Not while a password field is active." });
  expect(compose.helper.captures).toBe(0);
  expect(compose.engine.presses).toEqual([]);
});
