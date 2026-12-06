// Atlas's messages in a chat.
import { within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage, sessionLog } from "./open-session";

const rows = () => [...sessionLog().querySelectorAll<HTMLElement>("[data-msgrow]")];

function row(index: number): HTMLElement {
  const found = rows().at(index);
  if (!found) throw new Error(`no message row ${index}`);
  return found;
}

async function answeredInTwo(engine: FakeEngine) {
  const page = await openSessionPage(engine);
  await page.user.type(page.messageBox(), "Who haven't I replied to?{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.send("Checking your inbox now.");
    run.send("Sasha is waiting on your answer to PR #183.");
    run.complete();
  });
  return { ...page, run };
}

describe("Atlas's messages", () => {
  it("each sits in a box of its own, its words inside", async () => {
    const engine = new FakeEngine();
    await answeredInTwo(engine);
    const boxes = rows().map((row) => row.querySelector('[data-message="atlas"]'));
    expect(boxes.map((box) => box?.textContent)).toEqual([
      "Checking your inbox now.",
      "Sasha is waiting on your answer to PR #183.",
    ]);
  });

  it("put the reply's keys beside its last message, and only Copy beside an earlier one", async () => {
    const engine = new FakeEngine();
    await answeredInTwo(engine);
    const [first, last] = rows().map((row) =>
      within(row)
        .getAllByRole("button")
        .map((key) => key.getAttribute("aria-label")),
    );
    expect(first).toEqual(["Copy"]);
    expect(last).toEqual(["Copy", "Good answer", "Bad answer", "Ask it again"]);
    expect(within(sessionLog()).getAllByRole("button", { name: "Good answer" })).toHaveLength(1);
  });

  it("copy the words of the message the key sits beside", async () => {
    const engine = new FakeEngine();
    const { user } = await answeredInTwo(engine);
    await user.click(within(row(0)).getByRole("button", { name: "Copy" }));
    expect(await navigator.clipboard.readText()).toBe("Checking your inbox now.");
  });

  it("rate the reply from the keys beside its last message", async () => {
    const engine = new FakeEngine();
    const { user, run } = await answeredInTwo(engine);
    await user.click(within(row(-1)).getByRole("button", { name: "Good answer" }));
    await expect
      .poll(() => engine.requests.filter((request) => request.method === "reply.rate"))
      .toEqual([
        expect.objectContaining({
          params: expect.objectContaining({ session_id: run.sessionId, rating: "up" }),
        }),
      ]);
  });

  it("show no keys beside a message while Atlas is still working", async () => {
    const engine = new FakeEngine();
    const page = await openSessionPage(engine);
    await page.user.type(page.messageBox(), "Who haven't I replied to?{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.send("Checking your inbox now."));
    expect(within(row(0)).queryAllByRole("button")).toEqual([]);
  });

  it("keep each box's width from Atlas's first word to its last, the keys' room beside it", async () => {
    // jsdom has no layout: a flex row's width goes to the parts side by side in it, so the box
    // keeps its width while those parts stay the same as the keys arrive.
    const sideBySide = () => rows().map((row) => [...row.children].map((part) => part.className));
    const engine = new FakeEngine();
    const page = await openSessionPage(engine);
    await page.user.type(page.messageBox(), "Who haven't I replied to?{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      run.send("Checking your inbox now.");
      run.send("Sasha is waiting on your answer to PR #183.");
    });
    const working = sideBySide();
    await engineDoes(() => run.complete());
    expect(within(row(-1)).getAllByRole("button").length).toBeGreaterThan(0);
    expect(sideBySide()).toEqual(working);
  });
});
