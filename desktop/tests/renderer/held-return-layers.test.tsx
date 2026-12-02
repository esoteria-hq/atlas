// A held Return's repeats in a box that sends on Return are refused by two layers, each tested
// alone here (A-HELD-5 ruling 3): the box's own check (`components/ui/prompt-field.tsx`, G1) with
// no window guard at all, and the window's guard (`components/fresh-press-guard.ts`, G2) on a
// marked box that has no check of its own (the meeting write-up's Tell Atlas box). Each test fails
// when its one layer is switched off, whatever the other does.
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PromptField } from "../../src/renderer/components/ui/prompt-field";
import { calendar, NOW, openAcme, panel } from "./meeting-world";

const repeat = (element: Element) =>
  fireEvent.keyDown(element, { key: "Enter", code: "Enter", repeat: true });
const fresh = (element: Element) => fireEvent.keyDown(element, { key: "Enter", code: "Enter" });

it("G1: the chat box alone, with no window guard, sends nothing on six repeats and once on a fresh Return", () => {
  const submitted = vi.fn((event: { preventDefault: () => void }) => event.preventDefault());
  render(
    <form aria-label="Chat" onSubmit={submitted}>
      <PromptField aria-label="Message Atlas" defaultValue="Not ready to send" />
    </form>,
  );
  const box = screen.getByRole("textbox", { name: "Message Atlas" });
  box.focus();
  for (let i = 0; i < 6; i++) repeat(box);
  expect(submitted).not.toHaveBeenCalled();
  fresh(box);
  expect(submitted).toHaveBeenCalledTimes(1);
});

describe("G2: the window's guard on a marked box with no check of its own", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(NOW);
  });
  afterEach(() => vi.useRealTimers());

  it("the write-up's Tell Atlas box tells nothing on six repeats and once on a fresh Return", async () => {
    const meetings = calendar();
    const { user } = await openAcme(meetings);
    const writeUp = panel("Write-up");
    await user.click(within(writeUp).getByRole("button", { name: "Tell Atlas: Which deck?" }));
    const box = within(writeUp).getByRole("textbox", { name: "Which deck?" });
    await user.type(box, "The June one");
    for (let i = 0; i < 6; i++) repeat(box);
    await new Promise((done) => setTimeout(done, 50));
    expect(meetings.calls).toEqual([]);
    fresh(box);
    await waitFor(() => expect(meetings.calls).toEqual(["tell rec-acme 1 The June one"]));
  });
});
