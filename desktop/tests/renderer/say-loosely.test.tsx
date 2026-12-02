// Loose words said over Atlas's window (docs/adr/2026-10-14-inside-atlas-compose-works-the-page.md):
// words that aren't a phrase showing exactly go to the engine's reader with the phrases showing, and
// the one phrase it says they fit does what saying it exactly does. Two or more that fit run
// nothing: the capsule asks which. A phrase that sends runs from loose words only with a plain send
// word, which the window checks again itself, whatever the reader says: dropped, the words go
// into the window as any others do.
import { act, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { PageAnswer, PageRef } from "../../src/renderer/api/page-ask";
import { hidePhrases, phraseOf, showPhrases } from "../../src/renderer/store/say";
import { FakeEngine } from "./fake-engine";
import { CALENDAR_SUGGESTS } from "./atlas-suggests";
import { openMainWindow, railTo } from "./open-main-window";
import { NOW } from "./people-fixtures";
import { WEEK } from "./rolodex-week";

/** Opens the Rolodex on what the engine's own record holds, as the rep would. */
async function openRolodexOn(engine: FakeEngine) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, "Rolodex");
  await screen.findByRole("heading", { level: 1, name: "Rolodex" });
  return page;
}

/** The Calendar, with what Atlas suggests asking there. */
async function openCalendarOn(engine: FakeEngine, sources = {}) {
  const page = await openMainWindow({
    engine,
    sources: { suggestAsks: CALENDAR_SUGGESTS, ...sources },
  });
  await railTo(page.user, "Calendar");
  return page;
}

/** A phrase on the page that changes something, after its Undo; how many times it ran. */
const CHANGER = "test-change";
let changed = 0;
const showChange = () =>
  act(() =>
    showPhrases(CHANGER, [
      phraseOf(CHANGER, {
        words: "Mark them done",
        effect: "changes",
        doing: "Marking them done",
        run: () => void changed++,
      }),
      phraseOf(CHANGER, {
        words: "Mark them read",
        effect: "changes",
        doing: "Marking them read",
        run: () => void changed++,
      }),
    ]),
  );

/** The Rolodex open with "Mark them done" and "Mark them read" showing. */
async function withAChange() {
  const engine = new FakeEngine();
  engine.rolodexPages.fromRows(WEEK);
  const page = await openRolodexOn(engine);
  await showChange();
  return { ...page, engine };
}

/** Five seconds and a little: a spoken change's Undo running out. */
const undoRunsOut = () => act(() => vi.advanceTimersByTimeAsync(5_100));

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(NOW);
  changed = 0;
});
afterEach(() => {
  hidePhrases(CHANGER);
  vi.useRealTimers();
});

describe("loose words for one phrase showing", () => {
  it("“tick those off” does what “Mark them done” does: its Undo, then the change", async () => {
    const { engine, say } = await withAChange();
    engine.reader.fits("tick those off", "Mark them done");

    expect(await say("tick those off")).toMatchObject({
      kind: "acted",
      notice: "Marking them done in 5 seconds. Undo is on the page.",
    });
    expect(changed).toBe(0);

    await undoRunsOut();
    await waitFor(() => expect(changed).toBe(1));
  });

  it("the reader is sent the phrases showing, each once, and no card lit", async () => {
    const { engine, say } = await withAChange();

    await say("hmm, what now");

    const [sent] = engine.reader.sent;
    expect(sent?.card_lit).toBe(false);
    expect(sent?.question_waits).toBe(false);
    const words = sent?.phrases?.map((phrase) => phrase.words) ?? [];
    expect(words).toContain("Mark them done");
    expect(words).toContain("Approvals");
    expect(new Set(words).size).toBe(words.length);
    expect(new Set(sent?.phrases?.map((phrase) => phrase.id)).size).toBe(words.length);
    expect(sent?.phrases?.find((phrase) => phrase.words === "Mark them done")?.sends).toBe(false);
  });

  it("a suggestion shown cut short is read in full, and asks its question", async () => {
    const engine = new FakeEngine();
    const asked: string[] = [];
    const askAboutPage = async (_: PageRef, question: string): Promise<PageAnswer> => {
      asked.push(question);
      return { text: "Sep 28, the launch plan.", looked: [] };
    };
    const { user, say } = await openCalendarOn(engine, { askAboutPage });
    await user.click(await screen.findByRole("button", { name: /Ask about your calendar$/ }));
    await screen.findByRole("button", { name: "“When did I last meet…?”" });
    engine.reader.fits("when did I last meet someone", "When did I last meet someone I name?");

    expect(await say("when did I last meet someone")).toMatchObject({
      kind: "acted",
      notice: "Asking “When did I last meet…?”.",
    });
    const words = engine.reader.sent[0]?.phrases?.map((phrase) => phrase.words) ?? [];
    expect(words).not.toContain("When did I last meet…?");
    await waitFor(() => expect(asked).toEqual(["When did I last meet someone I name?"]));
  });
});

describe("loose words that fit two phrases", () => {
  it("run neither: the capsule is told both, and nothing is asked or changed", async () => {
    const { engine, say } = await withAChange();
    engine.reader.fits("sort these people out", "Mark them done", "Mark them read");

    expect(await say("sort these people out")).toEqual({
      kind: "which",
      phrases: ["Mark them done", "Mark them read"],
    });

    await undoRunsOut();
    expect(changed).toBe(0);
    expect(engine.requests.some((request) => request.method === "prompt.submit")).toBe(false);
    expect(screen.queryByText(/^Heard/)).toBeNull();
  });
});

describe("a phrase that sends, read from loose words", () => {
  const OWNER = "test-invite";
  let sent = 0;

  beforeEach(() => {
    sent = 0;
  });
  afterEach(() => void hidePhrases(OWNER));

  /** Find a time's send, as 07 declares it: it sends, after the Undo. */
  const showInvite = () =>
    act(() =>
      showPhrases(OWNER, [
        phraseOf(OWNER, {
          words: "Send the invite",
          effect: "sends",
          doing: "Sending the invite",
          run: () => void sent++,
        }),
      ]),
    );

  it("is dropped without a plain send word, even when the reader chose it", async () => {
    const { engine, say } = await openRolodexOn(new FakeEngine());
    await showInvite();
    engine.reader.fits("book it for them", "Send the invite");

    expect(await say("book it for them")).toEqual({ kind: "sent", to: "new-chat" });

    await undoRunsOut();
    expect(sent).toBe(0);
  });

  it("is dropped when the send word is taken back", async () => {
    const { engine, say } = await openRolodexOn(new FakeEngine());
    await showInvite();
    engine.reader.fits("don't send the invite yet", "Send the invite");

    expect(await say("don't send the invite yet")).toEqual({ kind: "sent", to: "new-chat" });
    await undoRunsOut();
    expect(sent).toBe(0);
  });

  it("runs after its Undo on a plain send word", async () => {
    const { engine, say } = await openRolodexOn(new FakeEngine());
    await showInvite();
    engine.reader.fits("yes, send it to them", "Send the invite");

    expect(await say("yes, send it to them")).toMatchObject({
      kind: "acted",
      notice: "Sending the invite in 5 seconds. Undo is on the page.",
    });
    expect(engine.reader.sent[0]?.phrases).toContainEqual(
      expect.objectContaining({ words: "Send the invite", sends: true }),
    );
    await undoRunsOut();
    expect(sent).toBe(1);
  });
});
