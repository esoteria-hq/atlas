// A voice memo Atlas sent shows as its memo.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage, sessionLog } from "./open-session";

const FIRST = "Your day starts with the Acme call at nine.";
const SECOND = "Then lunch with Jo, then the board deck.";

let played: string[] = [];
const audioOf = new Map<string, string>();

beforeEach(() => {
  played = [];
  let made = 0;
  vi.stubGlobal(
    "URL",
    Object.assign(URL, {
      createObjectURL: (blob: Blob) => {
        const url = `blob:memo-${++made}`;
        void blob.text().then((words) => audioOf.set(url, words));
        return url;
      },
      revokeObjectURL: vi.fn(),
    }),
  );
  vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(async function (
    this: HTMLMediaElement,
  ) {
    await waitFor(() => expect(audioOf.has(this.src)).toBe(true));
    played.push(audioOf.get(this.src) ?? "");
  });
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => undefined);
});

afterEach(() => vi.restoreAllMocks());

async function memoSent(engine: FakeEngine, truncated = false) {
  engine.voiceMemos.memo = { segments: [FIRST, SECOND], truncated };
  const page = await openSessionPage(engine);
  await page.user.type(page.messageBox(), "Send me a voice note summarising my day{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.send(`${FIRST} ${SECOND}`, { callId: "memo", voiceMemo: true });
    run.complete();
  });
  return page;
}

function memo(): HTMLElement {
  const found = sessionLog().querySelector<HTMLElement>("[data-voice-memo]");
  if (!found) throw new Error("no voice memo in the chat");
  return found;
}

function audio(): HTMLAudioElement {
  const found = memo().querySelector("audio");
  if (!found) throw new Error("the memo has no player");
  return found;
}

describe("a voice memo", () => {
  it("shows its words with Play, and asks for no speech until it is played", async () => {
    const engine = new FakeEngine();
    await memoSent(engine);
    expect(within(memo()).getByRole("button", { name: "Play voice memo" })).toBeInTheDocument();
    expect(memo().textContent).toContain("Your day starts with the Acme call at nine.");
    expect(engine.requests.filter(({ method }) => method.startsWith("voice_memo"))).toEqual([]);
  });

  it("plays its stretches one after another, then is ready to play again", async () => {
    const engine = new FakeEngine();
    const { user } = await memoSent(engine);
    await user.click(within(memo()).getByRole("button", { name: "Play voice memo" }));
    await waitFor(() => expect(played).toEqual([FIRST]));
    expect(within(memo()).getByRole("button", { name: "Pause voice memo" })).toBeInTheDocument();

    fireEvent.ended(audio());
    await waitFor(() => expect(played).toEqual([FIRST, SECOND]));
    fireEvent.ended(audio());

    expect(
      await within(memo()).findByRole("button", { name: "Play voice memo" }),
    ).toBeInTheDocument();
    expect(
      engine.requests
        .filter(({ method }) => method === "voice_memo.audio")
        .map(({ params }) => (params as { segment: number }).segment),
    ).toEqual([0, 1]);
  });

  it("pauses, and plays on from where it was", async () => {
    const engine = new FakeEngine();
    const { user } = await memoSent(engine);
    await user.click(within(memo()).getByRole("button", { name: "Play voice memo" }));
    await user.click(await within(memo()).findByRole("button", { name: "Pause voice memo" }));
    expect(HTMLMediaElement.prototype.pause).toHaveBeenCalled();

    await user.click(within(memo()).getByRole("button", { name: "Play voice memo" }));

    await waitFor(() => expect(played).toEqual([FIRST, FIRST]));
    expect(audio().getAttribute("src")).toBe([...audioOf.keys()][0]);
  });

  it("plays from a pressed word in a later stretch", async () => {
    const engine = new FakeEngine();
    const { user } = await memoSent(engine);
    await user.click(within(memo()).getByText("lunch"));
    await waitFor(() => expect(audio().getAttribute("src")).toBeTruthy());
    Object.defineProperty(audio(), "duration", { configurable: true, value: 4 });
    fireEvent.loadedMetadata(audio());

    await waitFor(() => expect(played).toEqual([SECOND]));
    expect(audio().currentTime).toBeGreaterThan(0);
  });

  it("says when the memo was too long to play whole", async () => {
    const engine = new FakeEngine();
    const { user } = await memoSent(engine, true);
    await user.click(within(memo()).getByRole("button", { name: "Play voice memo" }));
    expect(await screen.findByText("The rest of this memo is too long to play.")).toBeVisible();
  });

  it("says why when the voice can't speak it", async () => {
    const engine = new FakeEngine();
    engine.voiceMemoRefusal = "Atlas's voice is busy. Try playing the memo again in a minute.";
    const { user } = await memoSent(engine);
    await user.click(within(memo()).getByRole("button", { name: "Play voice memo" }));
    expect(await within(memo()).findByRole("alert")).toHaveTextContent("Atlas's voice is busy");
    expect(played).toEqual([]);
  });

  it("cycles playback speed 1x -> 1.5x -> 2x -> 1x and keeps it across stretches", async () => {
    const engine = new FakeEngine();
    const { user } = await memoSent(engine);
    await user.click(within(memo()).getByRole("button", { name: "Play voice memo" }));
    await waitFor(() => expect(played).toEqual([FIRST]));
    expect(audio().playbackRate).toBe(1);

    await user.click(within(memo()).getByRole("button", { name: "Playback speed 1x" }));
    expect(within(memo()).getByRole("button", { name: "Playback speed 1.5x" })).toBeVisible();
    expect(audio().playbackRate).toBe(1.5);

    fireEvent.ended(audio());
    await waitFor(() => expect(played).toEqual([FIRST, SECOND]));
    expect(audio().playbackRate).toBe(1.5);

    await user.click(within(memo()).getByRole("button", { name: "Playback speed 1.5x" }));
    expect(within(memo()).getByRole("button", { name: "Playback speed 2x" })).toBeVisible();
    expect(audio().playbackRate).toBe(2);

    await user.click(within(memo()).getByRole("button", { name: "Playback speed 2x" }));
    expect(within(memo()).getByRole("button", { name: "Playback speed 1x" })).toBeVisible();
    expect(audio().playbackRate).toBe(1);
  });

  it("seeks across the space between stretches when the range slider lands in the inter-segment gap", async () => {
    const engine = new FakeEngine();
    const { user } = await memoSent(engine);
    await user.click(within(memo()).getByRole("button", { name: "Play voice memo" }));
    await waitFor(() => expect(played).toEqual([FIRST]));

    const slider = within(memo()).getByRole("slider", { name: "Voice memo position" });
    expect(slider).toBeEnabled();
    fireEvent.change(slider, { target: { value: "518" } });

    await waitFor(() => expect(played).toEqual([FIRST, SECOND]));
  });
});
