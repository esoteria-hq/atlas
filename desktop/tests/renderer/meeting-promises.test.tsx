// A meeting's promises: what the user said they would do, handed to Atlas from the write-up.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setPressUndoMs } from "../../src/renderer/store/voice";
import { openMainWindow, railTo, statuses, undoRunsOut } from "./open-main-window";
import {
  NOW,
  RECORD,
  rolodex,
  calendar,
  sources,
  panel,
  acmeWith,
  toAcme,
  openAcme,
} from "./meeting-world";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("a meeting's promises", () => {
  it("after the call, leads with what the user promised; Ask Atlas to do it files it", async () => {
    const meetings = calendar();
    const { user } = await openAcme(meetings);
    expect(
      screen.getByText("Yours from this call: send the multi-year price in writing."),
    ).toBeInTheDocument();
    const writeUp = panel("Write-up");
    expect(screen.getByText("Recorded 3:01 to 3:42 pm.", { exact: false })).toBeVisible();
    expect(writeUp).toHaveTextContent(/Priya's promise.*Confirm the board date/);

    await user.click(
      within(writeUp).getByRole("button", {
        name: "Ask Atlas to do it: Send the multi-year price in writing",
      }),
    );
    await within(writeUp).findByText("Atlas is on it");
    expect(within(writeUp).getByText("Atlas is on it")).toBeInTheDocument();
    expect(meetings.calls).toEqual(["tell rec-acme 0 Go ahead."]);
  });

  it("a promise handed to Atlas still files when the user leaves the page during its Undo", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.setSystemTime(NOW);
    const meetings = calendar();
    const { user } = await openAcme(meetings);
    setPressUndoMs(5_000);
    await user.click(
      within(panel("Write-up")).getByRole("button", {
        name: "Ask Atlas to do it: Send the multi-year price in writing",
      }),
    );
    expect(within(panel("Write-up")).getByRole("button", { name: "Undo" })).toBeInTheDocument();

    await railTo(user, "Home");
    expect(meetings.calls).toEqual([]);
    await undoRunsOut();
    expect(meetings.calls).toEqual(["tell rec-acme 0 Go ahead."]);
  });

  it("tells Atlas what it needs for a commitment", async () => {
    const meetings = calendar();
    const { user } = await openAcme(meetings);
    const writeUp = panel("Write-up");
    await user.click(within(writeUp).getByRole("button", { name: "Tell Atlas: Which deck?" }));
    await user.type(
      within(writeUp).getByRole("textbox", { name: "Which deck?" }),
      "The June one{Enter}",
    );
    await waitFor(() => expect(meetings.calls).toEqual(["tell rec-acme 1 The June one"]));
  });

  it("“Tell Atlas” said to a promise that needs the user opens its box, never a new chat", async () => {
    const yours = RECORD.yours.map((c) =>
      c.index === 0 ? { ...c, filed: "waiting" as const } : c,
    );
    const page = await openAcme(acmeWith({ yours }));
    const writeUp = panel("Write-up");
    await within(writeUp).findByText("“Tell Atlas”");

    expect(await page.say("Tell Atlas")).toMatchObject({ kind: "acted" });
    expect(await within(writeUp).findByRole("textbox", { name: "Which deck?" })).toBeVisible();
  });

  it("a promise Atlas asked about or left on a card waits on the user, never Done", async () => {
    const yours = RECORD.yours.map((c) =>
      c.index === 0 ? { ...c, filed: "waiting" as const } : c,
    );
    await openAcme(acmeWith({ yours }));
    const writeUp = panel("Write-up");
    expect(within(writeUp).getByText("Waiting on you")).toBeInTheDocument();
    expect(within(writeUp).queryByText("Done")).toBeNull();
    expect(
      within(writeUp).queryByRole("button", {
        name: "Ask Atlas to do it: Send the multi-year price in writing",
      }),
    ).toBeNull();
    expect(
      screen.getByText("Yours from this call: send the multi-year price in writing."),
    ).toBeInTheDocument();
  });

  it("a promise wears a check only once it is done, and its state is a chip, not a box", async () => {
    const yours = RECORD.yours.map((c) => ({
      ...c,
      filed: c.index === 0 ? ("waiting" as const) : ("done" as const),
    }));
    await openAcme(acmeWith({ yours }));
    const writeUp = panel("Write-up");
    const card = (task: string) => within(writeUp).getByRole("region", { name: task });
    const open = card("Send the multi-year price in writing");
    const done = card("Share the pilot results deck");
    expect(open.querySelector("[data-icon]")).not.toHaveAttribute("data-icon", "check");
    expect(done.querySelector("[data-icon]")).toHaveAttribute("data-icon", "check");
    const chip = within(open).getByText("Waiting on you");
    expect(chip.parentElement).not.toBe(open);
    expect(chip.parentElement).toHaveClass("flex");
  });

  it("where the engine can't file a promise, it is asked in a chat in the user's words only", async () => {
    const engine = rolodex();
    const page = await openMainWindow({
      engine,
      sources: sources(calendar(), { tellAtlas: null }),
    });
    await toAcme(page.user, "The write-up");
    const writeUp = panel("Write-up");
    await page.user.click(within(writeUp).getByRole("button", { name: "Tell Atlas: Which deck?" }));
    await page.user.type(
      within(writeUp).getByRole("textbox", { name: "Which deck?" }),
      "The June one{Enter}",
    );
    await waitFor(() =>
      expect(
        engine.requests.flatMap((r) =>
          r.method === "prompt.submit" ? [(r.params as { text: string }).text] : [],
        ),
      ).toEqual([
        'Handle this promise from Acme check-in for me: Share the pilot results deck. You asked: "Which deck?" My answer: The June one',
      ]),
    );
  });

  it("when Atlas's task queue is full, a commitment isn't filed", async () => {
    const meetings = calendar();
    const busy = async () => "busy" as const;
    const { user } = await openAcme(meetings, { tellAtlas: busy });
    const writeUp = panel("Write-up");
    await user.click(
      within(writeUp).getByRole("button", {
        name: "Ask Atlas to do it: Send the multi-year price in writing",
      }),
    );
    await waitFor(() =>
      expect(statuses()).toContain("Atlas's task queue is full right now. Try again in a while."),
    );
    expect(within(writeUp).queryByText("Atlas is on it")).toBeNull();
  });
});
