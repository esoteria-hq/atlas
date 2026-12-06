// A meeting's page (old Atlas views/atlas/MeetingScreen.tsx, MeetingDocs.tsx, MeetingIdentity.tsx):
// opened from the Calendar on the document pressed, from ⌘K, a document, a person's page or a link;
// the brief with the invite and Join before the call; after it the write-up led by what the rep
// promised, the holes in the recording, the transcript with its speakers, renaming, the verdict and
// its note, and what the rep asked about it, which is kept. One scroll: no tabs.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Meeting } from "../../src/renderer/api/meetings";
import { FakeMeetings } from "./fake-meetings";
import { FakeTrail, unfoldTrail } from "./fake-trail";
import { openMainWindow, railTo, searchTo, settle, statuses } from "./open-main-window";
import {
  NOW,
  at,
  GLOBEX,
  ACME,
  RECORD,
  rolodex,
  calendar,
  sources,
  heading,
  panel,
  chat,
  keptAsks,
  acmeWith,
  openFromSearch,
  toAcme,
  openAcme,
} from "./meeting-world";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("a meeting's page", () => {
  it("opens from the Calendar on the document pressed, under the Calendar", async () => {
    await openAcme(calendar(), {}, "The transcript");
    // Pressed from the Calendar, the transcript (otherwise folded behind Show) is open.
    expect(screen.getByRole("heading", { level: 2, name: "Transcript" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Hide" })).toHaveAttribute("aria-expanded", "true");
    const line = within(panel("Transcript"))
      .getByText("The board wants the renewal settled.")
      .closest("p");
    expect(line).not.toBeNull();
    expect(within(line as HTMLElement).getByText("3:01")).toBeInTheDocument();
    expect(within(line as HTMLElement).getByRole("button", { name: "Priya Shah" })).toBeVisible();
    // The bar names where the page sits (Calendar); the page's own heading names the meeting.
    const crumbs = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect(within(crumbs).getByRole("button", { name: "Calendar" })).toBeInTheDocument();
    expect(crumbs.querySelector('[aria-current="page"]')).toHaveTextContent("Acme");
    expect(
      within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
        name: "Calendar",
      }),
    ).toHaveAttribute("aria-current", "page");
  });

  it("before the call: when it is, the brief under what the invite says, and Join", async () => {
    const { user } = await openMainWindow({ sources: sources() });
    await openFromSearch(user, "Globex renewal call", "Meeting");
    await heading("Globex renewal call");

    const when = within(screen.getByRole("list", { name: "At a glance" })).getAllByRole(
      "listitem",
    )[0] as HTMLElement;
    expect(within(when).getByText("Today")).toBeInTheDocument();
    expect(within(when).getByText("2:30 to 3:00")).toBeInTheDocument();
    // R98: the brief is ready and on the page under the head: no line restating the head, and no
    // key that opens the document the user is already reading.
    expect(screen.queryByText(/The brief is ready/)).toBeNull();
    expect(screen.queryByRole("button", { name: "What should I push for?" })).toBeNull();
    const brief = panel("Brief");
    expect(within(brief).getByRole("heading", { name: "On the invite" })).toBeInTheDocument();
    expect(within(brief).getByText("Globex HQ, floor 3")).toBeInTheDocument();
    expect(await within(brief).findByText("Marcus asked for 15% off.")).toBeInTheDocument();

    const opened = vi.spyOn(window.atlas.links, "open");
    expect(screen.getByText("The link on the invite: meet.example.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Join" }));
    expect(opened).toHaveBeenCalledWith("https://meet.example/globex");
    expect(screen.getByText("In the call")).toBeInTheDocument();
  });

  it("a name with a colon is said whole, in the bar and the page's line", async () => {
    // Live 2026-11-03 "Acme: pricing — debrief" showed as "Acme" in the window's title and as
    // "Acme ended at 1:31" on its page.
    const { user } = await openAcme(calendar());
    await user.click(screen.getByRole("button", { name: "Rename" }));
    const name = screen.getByRole("textbox", { name: "Meeting name" });
    await user.clear(name);
    await user.type(name, "Acme: pricing debrief{Enter}");
    expect(await heading("Acme: pricing debrief")).toBeInTheDocument();
    const crumbs = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect(crumbs.querySelector('[aria-current="page"]')).toHaveTextContent(
      "Acme: pricing debrief",
    );
    expect(screen.queryByText(/^Acme (ended|yesterday)/)).toBeNull();
  });

  it("a meeting on another day shows its call link, and Join only on its day", async () => {
    // Live 2026-11-03 a meeting booked for tomorrow with a Meet link showed no link at all.
    const later: Meeting = {
      ...GLOBEX,
      id: "globex-next",
      title: "Globex follow-up",
      start: at(10, 10).toISOString(),
      end: at(10, 10, 30).toISOString(),
      brief: { state: "absent" },
    };
    const { user } = await openMainWindow({
      sources: sources(new FakeMeetings([GLOBEX, ACME, later])),
    });
    await railTo(user, "Calendar");
    await user.click(await screen.findByRole("button", { name: /^Saturday, October 10/ }));
    const day = within(screen.getByRole("complementary", { name: "The day" }));
    // The day's one meeting is open already.
    await user.click(day.getByRole("button", { name: /Open the meeting/ }));
    await heading("Globex follow-up");
    expect(screen.getByText("The link on the invite: meet.example.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Join" })).toBeNull();
  });

  it("Escape goes up to Calendar with focus on the meeting that was left (Rule C.6, D-b5)", async () => {
    const { user } = await openMainWindow({ engine: rolodex(), sources: sources() });
    await railTo(user, "Calendar");
    const day = within(await screen.findByRole("complementary", { name: "The day" }));
    // Today's next meeting is open already.
    await user.click(await day.findByRole("button", { name: /Open the meeting/ }));
    await heading("Globex renewal call");
    await user.keyboard("{Escape}");
    await waitFor(() =>
      expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(/October 2026/),
    );
    await waitFor(() =>
      expect(document.activeElement).toBe(
        within(screen.getByRole("complementary", { name: "The day" })).getByRole("button", {
          name: /Globex renewal call/,
        }),
      ),
    );
  });

  it("Escape from a meeting on another day goes up to Calendar on that day, focus on it (D-b5)", async () => {
    const later: Meeting = {
      ...GLOBEX,
      id: "globex-next",
      title: "Globex follow-up",
      start: at(10, 10).toISOString(),
      end: at(10, 10, 30).toISOString(),
      brief: { state: "absent" },
    };
    const { user } = await openMainWindow({
      engine: rolodex(),
      sources: sources(new FakeMeetings([GLOBEX, ACME, later])),
    });
    await railTo(user, "Calendar");
    await user.click(await screen.findByRole("button", { name: /^Saturday, October 10/ }));
    const day = within(screen.getByRole("complementary", { name: "The day" }));
    await user.click(day.getByRole("button", { name: /Open the meeting/ }));
    await heading("Globex follow-up");
    await user.keyboard("{Escape}");
    await waitFor(() =>
      expect(document.activeElement).toBe(
        within(screen.getByRole("complementary", { name: "The day" })).getByRole("button", {
          name: /Globex follow-up/,
        }),
      ),
    );
  });

  it("after the call, leads with what the rep promised; Ask Atlas to do it files it", async () => {
    const meetings = calendar();
    const { user } = await openAcme(meetings);
    expect(
      screen.getByText("Yours from this call: send the multi-year price in writing."),
    ).toBeInTheDocument();
    const writeUp = panel("Write-up");
    expect(writeUp).toHaveTextContent("Recorded from 3:01 to 3:42.");
    expect(writeUp).toHaveTextContent("Priya: Confirm the board date");

    await user.click(
      within(writeUp).getByRole("button", {
        name: "Ask Atlas to do it: Send the multi-year price in writing",
      }),
    );
    // Filed after the yes's undo (none in tests); the card says so in place, no toast.
    await within(writeUp).findByText("Atlas is on it");
    expect(within(writeUp).getByText("Atlas is on it")).toBeInTheDocument();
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
    // Atlas has it already: no key asks it again.
    expect(
      within(writeUp).queryByRole("button", {
        name: "Ask Atlas to do it: Send the multi-year price in writing",
      }),
    ).toBeNull();
    // Still open, so the page's line leads with it.
    expect(
      screen.getByText("Yours from this call: send the multi-year price in writing."),
    ).toBeInTheDocument();
  });

  it("a promise wears a check only once it is done, and its state is a chip, not a box", async () => {
    // Issue 41 of .scratch/verification-2026-11-03: an open promise wore a check mark, and
    // Waiting on you stretched across the card like a text field.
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
    // The state sits in a row of its own, keeping to its words' width, never a direct child of
    // the card's column, which stretches it edge to edge.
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
    // The same words the engine's own filing shows: the promise picked and the user's answer,
    // nothing Atlas read out of the meeting put in their mouth.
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

  it("a speaker named in the transcript changes every line, and the write-up can follow", async () => {
    const meetings = calendar();
    const { user } = await openAcme(meetings, {}, "The transcript");
    await user.click(screen.getByRole("button", { name: "Speaker 2" }));
    await user.type(
      screen.getByRole("textbox", { name: "Who is Speaker 2" }),
      "Dana Whitfield{Enter}",
    );
    await waitFor(() =>
      expect(statuses()).toContain("Every line from Speaker 2 now says Dana Whitfield."),
    );

    await user.click(screen.getByRole("button", { name: "Rewrite the write-up" }));
    await waitFor(() =>
      expect(statuses()).toContain("Atlas rewrote the write-up with the new names.Undo"),
    );
    expect(meetings.calls).toEqual([
      "speaker rec-acme Speaker 2 Dana Whitfield",
      "rewrite rec-acme",
    ]);
  });

  it("renames the recorded meeting, and the page takes the new name", async () => {
    const meetings = calendar();
    const { user } = await openAcme(meetings);
    await user.click(screen.getByRole("button", { name: "Rename" }));
    const name = screen.getByRole("textbox", { name: "Meeting name" });
    await user.clear(name);
    await user.type(name, "Acme board prep");
    await user.click(screen.getByRole("button", { name: "Save name" }));
    expect(await heading("Acme board prep")).toBeInTheDocument();
    expect(meetings.calls).toEqual(["rename rec-acme Acme board prep"]);
  });

  it("a recording renamed off the calendar meeting Atlas filed it under opens on its own page", async () => {
    const meetings = calendar();
    // The engine takes the recording off the meeting it guessed into an unscheduled one of its own.
    const renameMeeting = async (recordId: string, name: string) => {
      meetings.calls.push(`rename ${recordId} ${name}`);
      meetings.meetings.push({ ...ACME, id: "recording-rec-acme", title: name, offCalendar: true });
      meetings.pages.set("recording-rec-acme", { record: { ...RECORD, title: name } });
      meetings.pages.set("acme", { record: null });
      return "recording-rec-acme";
    };
    const { user } = await openAcme(meetings, { renameMeeting });
    await user.click(screen.getByRole("button", { name: "Rename" }));
    const name = screen.getByRole("textbox", { name: "Meeting name" });
    await user.clear(name);
    await user.type(name, "Hiring sync{Enter}");
    expect(await heading("Hiring sync")).toBeInTheDocument();
    expect(meetings.calls).toEqual(["rename rec-acme Hiring sync"]);
  });

  it("a name that couldn't be saved says so and stays in the box", async () => {
    const refused = async () => {
      throw new Error("Atlas can't be reached");
    };
    const { user } = await openAcme(calendar(), { renameMeeting: refused });
    await user.click(screen.getByRole("button", { name: "Rename" }));
    await user.clear(screen.getByRole("textbox", { name: "Meeting name" }));
    await user.type(screen.getByRole("textbox", { name: "Meeting name" }), "Board prep{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Name couldn't be saved. Try again.",
    );
    expect(screen.getByRole("textbox", { name: "Meeting name" })).toHaveValue("Board prep");
  });

  it("a thumbs down asks what was off, and the box keeps the note with the write-up", async () => {
    const meetings = calendar();
    const asked: string[] = [];
    const answer = async (_page: unknown, question: string) => {
      asked.push(question);
      return { text: "Priya leads procurement.", looked: [] };
    };
    const { user } = await openAcme(meetings, { askAboutPage: answer });
    await user.click(screen.getByRole("button", { name: "Not good" }));
    await user.type(
      screen.getByRole("textbox", { name: "What was off in the write-up?" }),
      "It missed the seats{Enter}",
    );

    await waitFor(() =>
      expect(statuses()).toContain("Thanks. Atlas keeps that with the write-up."),
    );
    expect(meetings.calls).toEqual([
      "verdict rec-acme down",
      "verdict rec-acme down It missed the seats",
    ]);
    expect(asked).toEqual([]);
  });

  it("asking about it is answered on the page, under what was asked", async () => {
    const answer = async () => ({ text: "Priya leads procurement.", looked: [] });
    const { user } = await openAcme(calendar(), { askAboutPage: answer });
    await user.type(
      screen.getByRole("textbox", { name: "Ask about this call" }),
      "Who is Priya?{Enter}",
    );

    await waitFor(() => expect(chat()).toHaveTextContent("Priya leads procurement."));
  });

  it("a meeting that can't be read waits for Try again rather than a timer", async () => {
    vi.useFakeTimers({
      toFake: ["Date", "setInterval", "clearInterval", "setTimeout", "clearTimeout"],
      shouldAdvanceTime: true,
    });
    vi.setSystemTime(NOW);
    const meetings = calendar();
    let reads = 0;
    let reachable = false;
    const meeting = async (id: string) => {
      reads += 1;
      if (!reachable) throw new Error("Atlas can't be reached");
      return (await meetings.sources.meeting?.(id)) ?? null;
    };
    const { user } = await openMainWindow({
      engine: rolodex(),
      sources: sources(meetings, { meeting, createMeeting: async () => null }),
    });
    await railTo(user, "Calendar");
    await user.click(await screen.findByRole("button", { name: /^Thursday, October 8/ }));
    await user.click(
      within(screen.getByRole("complementary", { name: "The day" })).getByRole("button", {
        name: /The write-up/,
      }),
    );
    const failed = (await screen.findByText(/Atlas couldn.t read this meeting/)).closest("p");
    if (!failed) throw new Error("The failure has no line of its own");
    const before = reads;

    await vi.advanceTimersByTimeAsync(60_000);
    await settle();
    expect(reads).toBe(before);

    reachable = true;
    await user.click(within(failed).getByRole("button", { name: "Try again" }));
    expect(await heading("Acme check-in")).toBeInTheDocument();
    expect(within(panel("Write-up")).getByText(RECORD.summary)).toBeInTheDocument();
  });

  it("a meeting on screen that can't be read again stays, with Try again as one line", async () => {
    vi.useFakeTimers({
      toFake: ["Date", "setInterval", "clearInterval", "setTimeout", "clearTimeout"],
      shouldAdvanceTime: true,
    });
    vi.setSystemTime(NOW);
    const meetings = calendar();
    let reads = 0;
    let reachable = true;
    const meeting = async (id: string) => {
      reads += 1;
      if (!reachable) throw new Error("Atlas can't be reached");
      return (await meetings.sources.meeting?.(id)) ?? null;
    };
    const { user } = await openAcme(meetings, { meeting, createMeeting: async () => null });
    reachable = false;
    await railTo(user, "Calendar");
    await toAcme(user);
    const failed = (await screen.findByText(/Atlas couldn.t refresh this meeting/)).closest("p");
    if (!failed) throw new Error("The failure has no line of its own");
    expect(within(panel("Write-up")).getByText(RECORD.summary)).toBeInTheDocument();
    const before = reads;

    await vi.advanceTimersByTimeAsync(60_000);
    await settle();
    expect(reads).toBe(before);

    reachable = true;
    await user.click(within(failed).getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.queryByText(/Atlas couldn.t refresh/)).toBeNull());
    expect(reads).toBe(before + 1);
    expect(within(panel("Write-up")).getByText(RECORD.summary)).toBeInTheDocument();
  });

  it("says the holes in the recording, and folds what the check took out", async () => {
    const meetings = acmeWith({
      endedBy: "schedule",
      micSilent: true,
      unbacked: [
        { section: "decisions", line: "Acme signs this quarter." },
        { section: "keyPoints", line: "Seats double next year." },
      ],
    });
    const { user } = await openAcme(meetings);
    const writeUp = panel("Write-up");
    expect(
      within(writeUp).getByText(
        "Atlas stopped recording at the scheduled end. If the call ran on, the last part is not here.",
      ),
    ).toBeInTheDocument();
    expect(
      within(writeUp).getByText(
        "Your microphone was not captured, so this is the other side of the call only.",
      ),
    ).toBeInTheDocument();
    const fold = within(writeUp).getByText(
      "Atlas took out 2 lines of this write-up it could not back up from the transcript.",
    );
    await user.click(fold);
    expect(within(writeUp).getByText("Acme signs this quarter.")).toBeVisible();
    expect(within(writeUp).getByText("Decided")).toBeVisible();
  });

  it("after a call on the speakers, suggests headphones by the transcript, folded or shown", async () => {
    const headphones =
      "Atlas heard your speakers in your microphone on this call. Headphones next time give a cleaner transcript.";
    const { user } = await openAcme(acmeWith({ speakerBleed: true }));
    // The section the page scrolls to for its Transcript: its label, the line, then the turns.
    const transcript = document.getElementById("meeting-transcript");
    if (!transcript) throw new Error("the meeting page has no transcript section");
    const label = within(transcript).getByRole("heading", { level: 2, name: "Transcript" });
    const tip = within(transcript).getByText(headphones);
    expect(label.compareDocumentPosition(tip) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Show", expanded: false }));
    expect(
      within(panel("Transcript")).getByText("The board wants the renewal settled."),
    ).toBeVisible();
    expect(screen.getAllByText(headphones)).toHaveLength(1);
  });

  it("after a call with no speaker bleed, says nothing of headphones", async () => {
    await openAcme(calendar(), {}, "The transcript");
    expect(
      within(panel("Transcript")).getByText("The board wants the renewal settled."),
    ).toBeVisible();
    expect(screen.queryByText(/Headphones/)).toBeNull();
  });

  it("a write-up still being written is read again until it lands", async () => {
    vi.useFakeTimers({
      toFake: ["Date", "setInterval", "clearInterval", "setTimeout", "clearTimeout"],
      shouldAdvanceTime: true,
    });
    vi.setSystemTime(NOW);
    const meetings = acmeWith({ summary: "", writing: true });
    await openAcme(meetings);
    expect(
      within(panel("Write-up")).getByText("Atlas is writing it up from the recording."),
    ).toBeInTheDocument();

    meetings.pages.set("acme", { record: RECORD });
    await vi.advanceTimersByTimeAsync(30_000);
    await settle();
    expect(within(panel("Write-up")).getByText(RECORD.summary)).toBeInTheDocument();
  });

  it("a meeting with nothing still landing is read once, not again on a timer", async () => {
    vi.useFakeTimers({
      toFake: ["Date", "setInterval", "clearInterval", "setTimeout", "clearTimeout"],
      shouldAdvanceTime: true,
    });
    vi.setSystemTime(NOW);
    const meetings = calendar();
    let reads = 0;
    const meeting = async (id: string) => {
      reads += 1;
      return (await meetings.sources.meeting?.(id)) ?? null;
    };
    await openAcme(meetings, { meeting, createMeeting: async () => null });
    expect(within(panel("Write-up")).getByText(RECORD.summary)).toBeInTheDocument();
    const before = reads;

    await vi.advanceTimersByTimeAsync(60_000);
    await settle();
    expect(reads).toBe(before);
  });

  it("a recording no longer on the calendar says so, without its scheduled times", async () => {
    await openAcme(acmeWith({ calendarGone: true }));
    const details = screen.getByRole("group", { name: "Meeting details" });
    expect(
      within(details).getByText("This recording’s calendar event is no longer available."),
    ).toBeInTheDocument();
    expect(within(details).getByText("Recorded 3:01 to 3:42.")).toBeInTheDocument();
  });

  it("a meeting without a brief wears what the invite says on its write-up", async () => {
    await openAcme(acmeWith({}, { location: "Acme, room 4" }));
    const writeUp = panel("Write-up");
    expect(within(writeUp).getByRole("heading", { name: "On the invite" })).toBeInTheDocument();
    expect(within(writeUp).getByText("Acme, room 4")).toBeInTheDocument();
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

  it("an Atlas that can't rewrite says the write-up is as it was", async () => {
    const unavailable = async () => {
      throw new Error("unavailable");
    };
    const { user } = await openAcme(calendar(), { rewriteWriteUp: unavailable }, "The transcript");
    await user.click(screen.getByRole("button", { name: "Speaker 2" }));
    await user.type(screen.getByRole("textbox", { name: "Who is Speaker 2" }), "Dana{Enter}");
    await user.click(await screen.findByRole("button", { name: "Rewrite the write-up" }));
    await waitFor(() =>
      expect(statuses()).toContain(
        "Rewriting isn't available on this Atlas. The write-up is as it was.",
      ),
    );
  });

  it("a rewritten write-up can be put back", async () => {
    const meetings = acmeWith({ rewritten: true });
    const { user } = await openAcme(meetings);
    expect(
      within(panel("Write-up")).getByText("Atlas rewrote this from the corrected transcript."),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Put the earlier write-up back" }));
    await waitFor(() => expect(statuses()).toContain("The earlier write-up is back."));
    expect(meetings.calls).toEqual(["undo rewrite rec-acme"]);
  });

  it("a verdict Atlas couldn't keep is taken back", async () => {
    const refused = async () => {
      throw new Error("Atlas can't be reached");
    };
    const { user } = await openAcme(calendar(), { rateWriteUp: refused });
    const good = screen.getByRole("button", { name: "Good" });
    await user.click(good);
    await waitFor(() =>
      expect(statuses()).toContain("Atlas couldn't keep that just now. Try again."),
    );
    expect(good).toHaveAttribute("aria-pressed", "false");
  });

  it("a thumbs down leads to the box; the line offers no second way to ask (R98)", async () => {
    const { user } = await openAcme(calendar(), keptAsks().sources);
    expect(screen.queryByRole("button", { name: /Ask about this meeting$/ })).toBeNull();

    await user.click(screen.getByRole("button", { name: "Not good" }));
    await waitFor(() =>
      expect(screen.getByRole("textbox", { name: "What was off in the write-up?" })).toHaveFocus(),
    );
  });

  it("what was asked about the meeting is kept for the next visit", async () => {
    const asks = keptAsks();
    const { user } = await openAcme(calendar(), asks.sources);
    // R98: nothing restates the ask box before the first ask.
    expect(chat()).toBeEmptyDOMElement();
    await user.type(
      screen.getByRole("textbox", { name: "Ask about this call" }),
      "Who is Priya?{Enter}",
    );
    const answers = () => within(chat()).getByRole("region", { name: "Answers on this page" });
    await waitFor(() => expect(answers()).toHaveTextContent("Priya leads procurement."));

    await railTo(user, "Home");
    await toAcme(user);
    expect(await within(chat()).findByText("Who is Priya?")).toBeInTheDocument();
    expect(answers()).toHaveTextContent("Priya leads procurement.");
    expect([...asks.kept.keys()]).toEqual(["meeting-page:record:rec-acme"]);
  });

  it("a conversation Atlas couldn't open says so, and opens on Try again", async () => {
    const asks = keptAsks();
    let reachable = false;
    const keptConversation = async (key: string) => {
      if (!reachable) throw new Error("Atlas can't be reached");
      return (await asks.sources.keptConversation?.(key)) ?? [];
    };
    const { user } = await openAcme(calendar(), { ...asks.sources, keptConversation });
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Couldn't open this meeting's chat.",
    );
    reachable = true;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(chat()).toBeEmptyDOMElement();
  });

  it("joined from its page, the Calendar says the rep is in the call too", async () => {
    const { user } = await openMainWindow({ sources: sources() });
    await openFromSearch(user, "Globex renewal call", "Meeting");
    await heading("Globex renewal call");
    await user.click(screen.getByRole("button", { name: "Join" }));
    await railTo(user, "Calendar");
    const day = screen.getByRole("complementary", { name: "The day" });
    expect(await within(day).findByText("In the call")).toBeInTheDocument();
  });

  it("R98: a brief being written draws one sentence that does not repeat the head", async () => {
    const meetings = new FakeMeetings([{ ...GLOBEX, brief: { state: "drafting" } }]);
    const { user } = await openMainWindow({ sources: sources(meetings) });
    await openFromSearch(user, "Globex renewal call", "Meeting");
    await heading("Globex renewal call");
    expect(screen.getByText("Atlas is writing the brief.")).toBeInTheDocument();
    expect(screen.queryByText(/brief for Globex/)).toBeNull();
  });

  it("R98: people are plain rows, never chips; past three the rest fold under one row", async () => {
    const many = ["Marcus Lee", "Ana Ruiz", "Ben Ito", "Cy Park", "Di Moss"];
    const meetings = new FakeMeetings([{ ...GLOBEX, attendees: many }]);
    const { user } = await openMainWindow({ sources: sources(meetings) });
    await openFromSearch(user, "Globex renewal call", "Meeting");
    await heading("Globex renewal call");
    const guests = screen.getByRole("group", { name: "Guests" });
    const rows = () => within(guests).getAllByRole("listitem");
    // Three people and the fold row.
    expect(rows()).toHaveLength(4);
    for (const row of rows()) expect(row.className).not.toMatch(/shadow-\[inset/);
    expect(guests.querySelector('[class*="rounded-3xl"]')).toBeNull();
    const fold = within(guests).getByRole("button", { name: /2 more/ });
    expect(fold).toHaveAttribute("aria-expanded", "false");
    await user.click(fold);
    expect(rows()).toHaveLength(5);
    expect(within(guests).queryByRole("button", { name: /more/ })).toBeNull();
  });

  it("an invite with nobody on it still shows the rep", async () => {
    const meetings = new FakeMeetings([{ ...GLOBEX, attendees: [] }]);
    const rep = async () => ({ name: "Jordan Avery", addresses: [] });
    const { user } = await openMainWindow({ sources: sources(meetings, { rep }) });
    await openFromSearch(user, "Globex renewal call", "Meeting");
    await heading("Globex renewal call");
    expect(screen.getByText("Jordan (you)")).toBeInTheDocument();
  });

  it("the brief lists what Atlas read, the meeting's own invite aside", async () => {
    const { user } = await openMainWindow({ sources: sources() });
    await openFromSearch(user, "Globex renewal call", "Meeting");
    const brief = panel("Brief");
    const read = await within(brief).findByRole("region", { name: "Recorded sources" });
    expect(within(read).getByRole("heading", { name: /What Atlas read/ })).toBeInTheDocument();
    await user.click(within(read).getByRole("button", { name: /What Atlas read/ }));
    expect(within(read).getByText(/Marcus's email about seats/)).toBeVisible();
    expect(within(read).queryByText(/Globex renewal call invite/)).toBeNull();
    expect(within(brief).queryByRole("heading", { name: "Sources" })).toBeNull();
  });

  it("someone on it the Rolodex has opens their page", async () => {
    const { user } = await openAcme();
    await user.click(screen.getByRole("button", { name: /Priya Shah/ }));
    expect(await heading("Priya Shah")).toBeInTheDocument();
  });

  it("a person's page leads with a meeting with them today, and opens it", async () => {
    const { user } = await openMainWindow({ engine: rolodex(), sources: sources() });
    await railTo(user, "Rolodex");
    await user.click(
      await within(screen.getByRole("tabpanel")).findByRole("button", { name: /Marcus Lee/ }),
    );
    await heading("Marcus Lee");
    expect(await screen.findByText(/Globex renewal call\.$/)).toHaveTextContent(
      "Today at 2:30 pm: Globex renewal call.",
    );
    await user.click(screen.getByRole("button", { name: "Open the meeting" }));
    expect(await heading("Globex renewal call")).toBeInTheDocument();
  });

  it("a meeting's brief in Documents opens the meeting", async () => {
    const { user } = await openMainWindow({ sources: sources() });
    await searchTo(user, "Documents");
    await user.click(await screen.findByRole("button", { name: /Globex renewal call/ }));
    await user.click(await screen.findByRole("button", { name: "Open the meeting" }));
    expect(await heading("Globex renewal call")).toBeInTheDocument();
  });

  it("a link to a meeting no longer on the calendar says so, with the way back", async () => {
    const trail = new FakeTrail(
      [
        {
          id: "m",
          kind: "did",
          text: "Wrote up the Initech call",
          link: { to: "meeting", id: "gone" },
          hoursAgo: 3,
        },
      ],
      NOW,
    );
    const { user } = await openMainWindow({ sources: { ...sources(), ...trail.sources } });
    await searchTo(user, "What Atlas did");
    await unfoldTrail(user);
    await user.click(await screen.findByRole("button", { name: /Wrote up the Initech call/ }));
    expect(await heading("Not on your calendar")).toBeInTheDocument();
    expect(
      screen.getByText("Atlas can't find this meeting on the calendars it reads."),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Back to Calendar" }));
    expect(await heading("Calendar, October 2026")).toBeInTheDocument();
  });
});
