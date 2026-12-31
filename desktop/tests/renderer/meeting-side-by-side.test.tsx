// A recorded call in a wide window: its transcript stands beside the write-up, and what the
// write-up quotes lights the line it was said on.
import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { turnOf } from "../../src/renderer/app/meeting/quoted";
import { unnamedVoice } from "../../src/renderer/app/meeting/voices";
import { acmeWith, NOW, openAcme, panel, RECORD } from "./meeting-world";

describe("the line some words were said on", () => {
  const turns = [
    { atSec: 1, speaker: "You", text: "Fine." },
    { atSec: 4, speaker: "You", text: "I’ll send the price, in writing, by Friday." },
    { atSec: 9, speaker: "Priya", text: "Then we move to a three-year term" },
  ];
  it("is found whatever its marks and case, and where the quote runs past it", () => {
    expect(turnOf(turns, "i'll send the price in writing")).toBe(1);
    expect(turnOf(turns, "Then we move to a three-year term, agreed.")).toBe(2);
  });
  it("is none for words nobody said, or none at all", () => {
    expect(turnOf(turns, "We sign tomorrow")).toBeNull();
    expect(turnOf(turns, null)).toBeNull();
  });
});

describe("a voice no one has named", () => {
  const who = (name: string, you = false) => ({ name, you, person: null, address: null });
  it("may be the only guest without one; with two of either, no one is guessed", () => {
    const solo = { ...RECORD, turns: RECORD.turns.map((t) => ({ ...t, speaker: "Speaker 2" })) };
    const priya = who("Priya Shah");
    expect(unnamedVoice(solo, [priya, who("Dana", true)]).sole).toBe("Speaker 2");
    expect(unnamedVoice(solo, [priya, who("Marcus Lee")]).sole).toBeNull();
    // Priya already speaks by name, so the other voice isn't hers.
    expect(unnamedVoice(RECORD, [priya]).sole).toBeNull();
  });
});

describe("in a wide window", () => {
  let restore: (() => void) | null = null;
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(NOW);
    const drawn = window.matchMedia;
    window.matchMedia = ((query: string) => ({
      ...drawn?.(query),
      media: query,
      matches: /min-width/.test(query),
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    })) as typeof window.matchMedia;
    restore = () => {
      window.matchMedia = drawn;
    };
  });
  afterEach(() => {
    restore?.();
    vi.useRealTimers();
  });

  it("the transcript is there with the write-up, no tab for it, and a promise lights its line", async () => {
    await openAcme(
      acmeWith({
        yours: [
          {
            index: 0,
            task: "Send the multi-year price in writing",
            quote: "You'll have it in writing by Friday.",
            doer: "atlas",
          },
        ],
      }),
    );
    expect(panel("Write-up")).toBeVisible();
    const transcript = within(panel("Transcript"));
    const line = transcript.getByText(RECORD.turns[1]?.text ?? "").closest("p");
    expect(screen.queryByRole("tab", { name: "Transcript" })).toBeNull();

    // The words are there to see beside it, so the promise doesn't say them again.
    expect(screen.queryByText("“You'll have it in writing by Friday.”")).toBeNull();
    const promise = screen.getByText("Send the multi-year price in writing");
    fireEvent.pointerOver(promise);
    expect(line).toHaveAttribute("data-lit");
    fireEvent.pointerOut(promise);
    expect(line).not.toHaveAttribute("data-lit");
  });
});
