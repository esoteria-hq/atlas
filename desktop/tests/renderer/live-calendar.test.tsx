// The real page adapter reads and creates meetings over the same typed engine socket as chat.
import { act, screen, within, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { MeetingCaptureState } from "../../src/contract/generated";
import { micNeeded } from "../../src/shared/meeting-words";
import type { NotificationTarget } from "../../src/contract/generated";
import { engineDoes } from "./open-session";
import { drawn } from "./fake-screen-view";
import { FakeEngine } from "./fake-engine";
import { pageFromRow } from "./fake-rolodex-pages";
import { openMainWindow, railTo, settle, statuses } from "./open-main-window";
import { PRIYA, WEEK } from "./rolodex-week";

/** What a recording refused for the microphone says, on this computer. */
const MIC = micNeeded(process.platform);

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 9, 10, 8));
});
afterEach(() => vi.useRealTimers());
function engineWithMeeting() {
  const engine = new FakeEngine();
  engine.calendar.accounts = [{ id: "rep", address: "rep@example.com", provider: "google" }];
  engine.calendar.meetings = [
    {
      id: "buyer",
      title: "Buyer call",
      start: new Date(2026, 9, 10, 9).toISOString(),
      end: new Date(2026, 9, 10, 10).toISOString(),
      attendees: ["buyer@example.com"],
      join_url: "https://meet.google.com/abc-defg-hij",
      transcript_state: "ready",
    },
  ];
  return engine;
}
it("creates a real invite from the calendar form and opens its meeting page without briefs", async () => {
  const engine = engineWithMeeting();
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  // R97: New meeting is a ghost text key, as Record a meeting is; no outline, no black key.
  expect(await screen.findByRole("button", { name: "New meeting" })).toHaveAttribute(
    "data-variant",
    "ghost",
  );
  await user.click(await screen.findByRole("button", { name: "New meeting" }));
  // Find a time opens first (blocks to pick); the form is its "by hand" fallback.
  await user.click(await screen.findByRole("button", { name: "Set the time by hand" }));
  const form = within(screen.getByRole("form", { name: "New meeting" }));
  // The zone by its name, never an IANA id (live 2026-11-03 "Asia/Calcutta" here, Asia/Kolkata
  // elsewhere).
  const zone = new Intl.DateTimeFormat("en-US", { timeZoneName: "long" })
    .formatToParts(new Date())
    .find((part) => part.type === "timeZoneName")?.value;
  expect(
    form.getByText(`Create on rep@example.com's calendar. Times are in ${zone}.`),
  ).toBeVisible();
  await user.type(form.getByLabelText("Title"), "Follow-up call");
  await user.type(form.getByLabelText("Guests"), "buyer@example.com");
  await user.click(form.getByRole("button", { name: "Create meeting" }));
  await screen.findByText(/This overlaps Buyer call/);
  expect(engine.requests.filter((r) => r.method === "calendar.create")).toHaveLength(0);
  await user.click(form.getByRole("button", { name: "Create anyway" }));
  await screen.findByRole("heading", { name: "Follow-up call" });
  const create = engine.requests.find((r) => r.method === "calendar.create");
  expect(create?.params).toMatchObject({
    title: "Follow-up call",
    attendees: ["buyer@example.com"],
    connection_id: "rep",
    conference: true,
  });
  // By moment: before the call, no Brief Atlas hasn't written and no empty Write-up or Transcript,
  // one line saying when they come, and asking about the meeting with its own place for the answers.
  expect(screen.queryByRole("heading", { level: 2, name: "Brief" })).not.toBeInTheDocument();
  expect(screen.queryByRole("heading", { level: 2, name: "Write-up" })).not.toBeInTheDocument();
  expect(screen.queryByRole("heading", { level: 2, name: "Transcript" })).not.toBeInTheDocument();
  expect(
    screen.getByText("The write-up and transcript land here after the call."),
  ).toBeInTheDocument();
  expect(screen.getByRole("textbox", { name: /Ask about/ })).toBeInTheDocument();
  expect(
    screen.getByRole("region", { name: "What you asked about this meeting" }),
  ).toBeInTheDocument();
});
it("reads timed speaker turns, renames a speaker and downloads the stored transcript", async () => {
  const engine = engineWithMeeting();
  engine.calendar.records.set("buyer", {
    id: "take",
    meeting_id: "buyer",
    title: "Buyer call",
    state: "ready",
    started_at: new Date(2026, 9, 10, 9).toISOString(),
    ended_at: new Date(2026, 9, 10, 10).toISOString(),
    turns: [{ at_sec: 12, speaker: "Speaker 1", text: "Send the quote on Friday." }],
  });
  const save = vi.fn<(name: string, bytes: Uint8Array) => Promise<boolean>>(async () => true);
  const { user } = await openMainWindow({
    engine,
    served: { meetings: "engine" },
    bridge: {
      files: {
        saveToDownloads: save,
      },
    },
  });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  // The transcript waits behind Show under its heading.
  await user.click(await screen.findByRole("button", { name: "Show" }));
  await screen.findByText("Send the quote on Friday.");
  await user.click(screen.getByRole("button", { name: "Speaker 1" }));
  await user.type(screen.getByLabelText("Who is Speaker 1"), "Buyer");
  await user.click(screen.getByRole("button", { name: "Save the name" }));
  await screen.findByRole("button", { name: "Buyer" });
  await user.click(screen.getByRole("button", { name: "Download transcript" }));
  await waitFor(() => expect(save).toHaveBeenCalled());
  expect(save.mock.calls[0]?.[0]).toBe("Buyer call transcript.txt");
  expect(screen.queryByText("Rewrite the write-up")).not.toBeInTheDocument();
});

it("a recording the engine says heard the speakers suggests headphones by its transcript", async () => {
  const engine = engineWithMeeting();
  engine.calendar.records.set("buyer", {
    id: "take",
    meeting_id: "buyer",
    title: "Buyer call",
    state: "ready",
    started_at: new Date(2026, 9, 10, 9).toISOString(),
    ended_at: new Date(2026, 9, 10, 10).toISOString(),
    turns: [{ at_sec: 12, speaker: "Speaker 1", text: "Send the quote on Friday." }],
    speaker_bleed: true,
  });
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));

  expect(
    await screen.findByText(
      "Atlas heard your speakers in your microphone on this call. Headphones next time give a cleaner transcript.",
    ),
  ).toBeVisible();
});

it("the transcript's question, a moment Atlas found in the call, is also a click that asks it about the meeting", async () => {
  const engine = engineWithMeeting();
  engine.calendar.records.set("buyer", {
    id: "take",
    meeting_id: "buyer",
    title: "Buyer call",
    state: "ready",
    started_at: new Date(2026, 9, 10, 9).toISOString(),
    ended_at: new Date(2026, 9, 10, 10).toISOString(),
    turns: [{ at_sec: 12, speaker: "Speaker 1", text: "Fifteen percent works for us." }],
    write_up: {
      write_up_id: "w1",
      summary: "The buyer takes fifteen percent.",
      decisions: [],
      risks: [],
      promises: [],
      unbacked: [],
      moments: ["Where did they agree to fifteen percent?"],
    },
  });
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));

  await user.click(
    await screen.findByRole("button", { name: "“Where did they agree to fifteen percent?”" }),
  );

  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "meeting.ask")?.params).toMatchObject({
      meeting_id: "buyer",
      text: "Where did they agree to fifteen percent?",
    }),
  );
});

it("records without an invite and labels and renames the unscheduled meeting", async () => {
  const engine = engineWithMeeting();
  engine.calendar.accounts = [];
  const meeting = engine.calendar.meetings[0];
  if (!meeting) throw new Error("Missing test meeting");
  meeting.off_calendar = true;
  meeting.title = "Zoom meeting";
  meeting.join_url = null;
  engine.calendar.records.set("buyer", {
    id: "take",
    meeting_id: "buyer",
    title: "Zoom meeting",
    state: "ready",
    started_at: meeting.start,
    ended_at: meeting.end,
    turns: [],
  });
  const start = vi.fn(async () => undefined);
  const { user } = await openMainWindow({
    engine,
    served: { meetings: "engine" },
    bridge: {
      meetings: {
        state: async () => ({ state: "idle" }),
        start,
        stop: async () => undefined,
        onState: () => () => undefined,
      },
    },
  });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: "Record a meeting" }));
  expect(start).toHaveBeenCalledWith(null);
  await user.click(screen.getByRole("button", { name: /Open the meeting/ }));
  await screen.findByText(/Not on your calendar/);
  await user.click(screen.getByRole("button", { name: "Rename" }));
  await user.clear(screen.getByLabelText("Meeting name"));
  await user.type(screen.getByLabelText("Meeting name"), "Acme pricing call");
  await user.click(screen.getByRole("button", { name: "Save name" }));
  await screen.findByRole("heading", { name: "Acme pricing call" });
});

it("a recording where nobody spoke says so, never that it's written up", async () => {
  // Live 2026-11-03 twenty seconds of silence read "It's written up." (the engine writes a
  // no-speech note, so its write-up is ready). The engine says nobody spoke.
  const engine = engineWithMeeting();
  const meeting = engine.calendar.meetings[0];
  if (!meeting) throw new Error("Missing test meeting");
  // An hour before the test's now: over.
  meeting.start = new Date(2026, 9, 10, 7).toISOString();
  meeting.end = new Date(2026, 9, 10, 7, 20).toISOString();
  meeting.write_up_state = "ready";
  meeting.unwritten = "no_speech";
  engine.calendar.records.set("buyer", {
    id: "quiet",
    meeting_id: "buyer",
    title: "Buyer call",
    state: "ready",
    started_at: meeting.start,
    ended_at: meeting.end,
    turns: [],
    skipped: "no_speech",
  });
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  await screen.findByRole("heading", { name: "Buyer call" });
  expect(await screen.findByText(/It was recorded, but nobody spoke\./)).toBeInTheDocument();
  expect(screen.queryByText(/It's written up/)).toBeNull();
});

/** A held call with Priya, written up in parts: her page also owes what earlier meetings
 * promised. */
function writtenUpMeeting() {
  const engine = engineWithMeeting();
  engine.rolodexPages.fromRows(WEEK);
  engine.rolodexPages.add(
    pageFromRow(PRIYA, {
      owes: [
        { who: "user", what: "Send the pilot scope", due: "2026-10-12", lapsed: false },
        { who: "them", what: "Security review", due: "2026-10-15", lapsed: false },
      ],
    }),
  );
  const meeting = engine.calendar.meetings[0];
  if (!meeting) throw new Error("Missing test meeting");
  meeting.attendees = ["priya@acme.com"];
  meeting.briefs_enabled = true;
  meeting.write_up_state = "ready";
  meeting.write_up_id = "write-up";
  engine.calendar.records.set("buyer", {
    id: "take",
    meeting_id: "buyer",
    title: "Buyer call",
    state: "ready",
    started_at: meeting.start,
    ended_at: meeting.end,
    turns: [{ at_sec: 12, speaker: "You", text: "I'll send the multi-year price by Friday." }],
    write_up: {
      write_up_id: "write-up",
      summary: "Priya takes the multi-year renewal to the board.",
      decisions: ["Acme moves to a three-year term."],
      risks: [
        {
          text: "The board may not meet this quarter.",
          basis: "said",
          quote: "the board might not sit before December",
        },
        { text: "Nobody owns the security review.", basis: "inferred", quote: null },
      ],
      promises: [
        {
          index: 0,
          whose: "user",
          who: "Priya",
          task: "Send the multi-year price in writing",
          quote: "I'll send the multi-year price by Friday.",
          condition: null,
          due: "2026-10-16",
          doer: "atlas",
          needs: null,
        },
        {
          index: 1,
          whose: "user",
          who: "Priya",
          task: "Share the pilot results deck",
          quote: "I'll share the pilot deck",
          condition: "if legal signs off",
          due: null,
          doer: "atlas",
          needs: "Which deck?",
        },
        {
          index: 2,
          whose: "theirs",
          who: "Priya Shah",
          task: "Confirm the board date",
          quote: "I'll confirm the board date",
          condition: null,
          due: "next week",
          doer: null,
          needs: null,
        },
      ],
      unbacked: [{ section: "decisions", line: "Acme drops the pilot." }],
    },
  });
  return engine;
}

it("after the call, the write-up shows its parts and this meeting's promises only", async () => {
  vi.setSystemTime(new Date(2026, 9, 10, 11));
  const engine = writtenUpMeeting();
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  const writeUp = within(await screen.findByRole("region", { name: "Write-up" }));
  expect(
    await writeUp.findByText("Priya takes the multi-year renewal to the board."),
  ).toBeVisible();
  expect(writeUp.getByText("Acme moves to a three-year term.")).toBeVisible();
  expect(writeUp.getByText("The board may not meet this quarter.")).toBeVisible();
  // A risk raised in the meeting shows its words; one Atlas read into it says it is Atlas's.
  expect(writeUp.getByText("“the board might not sit before December”")).toBeVisible();
  expect(writeUp.getByText("Nobody owns the security review.")).toBeVisible();
  expect(writeUp.getByText("Atlas's reading of the call")).toBeVisible();
  // A promise made with a condition keeps it.
  expect(writeUp.getByText("Said with a condition: “if legal signs off”")).toBeVisible();
  expect(writeUp.getByText("“I'll send the multi-year price by Friday.”")).toBeVisible();
  expect(writeUp.getByText(/Confirm the board date/)).toHaveTextContent(
    "Priya: Confirm the board date",
  );
  expect(writeUp.getByText("Acme drops the pilot.")).toBeInTheDocument();
  // Promises from Priya's other meetings stay on her page, not this meeting's.
  expect(screen.queryByText("Send the pilot scope")).not.toBeInTheDocument();
  expect(screen.queryByText(/Security review/)).not.toBeInTheDocument();

  await user.click(
    writeUp.getByRole("button", {
      name: "Ask Atlas to do it: Send the multi-year price in writing",
    }),
  );
  await writeUp.findByText("Atlas is on it");
  expect(engine.requests.filter((r) => r.method === "write_up.tell").map((r) => r.params)).toEqual([
    { recording_id: "take", index: 0, answer: "Go ahead." },
  ]);
  // The engine files it as a task of its own: a promise Atlas is on stays so on the next read.
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  const again = within(await screen.findByRole("region", { name: "Write-up" }));
  expect(await again.findByText("Atlas is on it")).toBeVisible();
  expect(
    again.queryByRole("button", { name: /Ask Atlas to do it: Send the multi-year/ }),
  ).toBeNull();
});

it("tells Atlas what a promise needs, and Atlas takes it on with the answer", async () => {
  vi.setSystemTime(new Date(2026, 9, 10, 11));
  const engine = writtenUpMeeting();
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  const writeUp = within(await screen.findByRole("region", { name: "Write-up" }));
  await user.click(await writeUp.findByRole("button", { name: "Tell Atlas: Which deck?" }));
  await user.type(writeUp.getByRole("textbox", { name: "Which deck?" }), "The June one{Enter}");
  await writeUp.findByText("Atlas is on it");
  expect(engine.requests.filter((r) => r.method === "write_up.tell").map((r) => r.params)).toEqual([
    { recording_id: "take", index: 1, answer: "The June one" },
  ]);
  // Filed by the engine, not asked in a chat the page started.
  expect(engine.requests.some((r) => r.method === "prompt.submit")).toBe(false);
});

it("when Atlas's task queue is full, Tell Atlas says so and files nothing", async () => {
  vi.setSystemTime(new Date(2026, 9, 10, 11));
  const engine = writtenUpMeeting();
  engine.calendar.tell = "busy";
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  const writeUp = within(await screen.findByRole("region", { name: "Write-up" }));
  await user.click(
    await writeUp.findByRole("button", {
      name: "Ask Atlas to do it: Send the multi-year price in writing",
    }),
  );
  await waitFor(() =>
    expect(statuses()).toContain("Atlas's task queue is full right now. Try again in a while."),
  );
  expect(writeUp.queryByText("Atlas is on it")).toBeNull();
});

it("a thumbs up or down on the write-up, and what was off, are kept by the engine", async () => {
  vi.setSystemTime(new Date(2026, 9, 10, 11));
  const engine = writtenUpMeeting();
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  await screen.findByRole("region", { name: "Write-up" });
  await user.click(screen.getByRole("button", { name: "Good" }));
  await user.click(screen.getByRole("button", { name: "Not good" }));
  const box = await screen.findByRole("textbox", { name: "What was off in the write-up?" });
  await user.type(box, "Lead with the pricing.{Enter}");
  await waitFor(() => expect(statuses()).toContain("Thanks. Atlas keeps that with the write-up."));
  expect(engine.requests.filter((r) => r.method === "write_up.rate").map((r) => r.params)).toEqual([
    { recording_id: "take", verdict: "up" },
    { recording_id: "take", verdict: "down" },
    { recording_id: "take", verdict: "down", note: "Lead with the pricing." },
  ]);
  // The verdict is the engine's: it shows again on the next visit.
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  await screen.findByRole("region", { name: "Write-up" });
  expect(screen.getByRole("button", { name: "Not good" })).toHaveAttribute("aria-pressed", "true");
});

it("renaming a speaker offers the rewrite, and Undo puts the earlier write-up back", async () => {
  vi.setSystemTime(new Date(2026, 9, 10, 11));
  const engine = writtenUpMeeting();
  const record = engine.calendar.records.get("buyer");
  record?.turns?.push({ at_sec: 40, speaker: "Speaker 2", text: "We go to three years." });
  engine.calendar.rewrite = {
    summary: "Dana takes the three-year renewal to the board.",
    decisions: [],
    risks: [],
    promises: [],
    unbacked: [],
  };
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  await user.click(await screen.findByRole("button", { name: "Show" }));
  await user.click(await screen.findByRole("button", { name: "Speaker 2" }));
  await user.type(screen.getByLabelText("Who is Speaker 2"), "Dana{Enter}");
  await user.click(await screen.findByRole("button", { name: "Rewrite the write-up" }));
  await waitFor(() =>
    expect(statuses()).toContain("Atlas rewrote the write-up with the new names.Undo"),
  );
  const writeUp = within(screen.getByRole("region", { name: "Write-up" }));
  expect(await writeUp.findByText("Dana takes the three-year renewal to the board.")).toBeVisible();
  expect(writeUp.getByText("Atlas rewrote this from the corrected transcript.")).toBeVisible();

  await user.click(writeUp.getByRole("button", { name: "Put the earlier write-up back" }));
  expect(
    await writeUp.findByText("Priya takes the multi-year renewal to the board."),
  ).toBeVisible();
  expect(engine.requests.map((r) => r.method)).toEqual(
    expect.arrayContaining(["write_up.rewrite", "write_up.undo_rewrite"]),
  );
});

function meetingWithPausedTask(wait: "budget" | "sign-in") {
  const engine = engineWithMeeting();
  engine.seed("meeting-chat", [["rep", "Research this buyer"]], "Meeting research");
  engine.calendar.chatSessions.set("buyer", "meeting-chat");
  engine.tasks.set("meeting-task", {
    steps: [],
    id: "meeting-task",
    session_id: "meeting-chat",
    instruction: "Research this buyer",
    parent_id: null,
    status: "waiting",
    wait_reason: wait,
    result: "",
    stop_requested: false,
    iterations: 2,
    spent_usd: 0.8,
    reserved_usd: 0.15,
    created_at: 1,
    updated_at: 2,
  });
  return engine;
}

it("controls a persisted meeting task without submitting a new prompt", async () => {
  const engine = meetingWithPausedTask("budget");
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  const progress = within(await screen.findByRole("region", { name: "Task progress" }));
  expect(progress.getByText("Paused at its spending limit")).toBeInTheDocument();
  await user.click(progress.getByRole("button", { name: "Stop this" }));
  expect(engine.requests.find((r) => r.method === "task.stop")?.params).toEqual({
    task_id: "meeting-task",
  });
  expect(engine.calls).not.toContain("prompt.submit");
  expect(engine.calls).not.toContain("meeting.ask");
});

it("a meeting's task progress that can't be read waits for Try again rather than a timer", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(new Date(2026, 9, 10, 8));
  const engine = meetingWithPausedTask("budget");
  const history = engine.handlers["meeting.history"];
  engine.handlers["meeting.history"] = (_params, { refuse }) =>
    refuse({ code: -32603, message: "Temporary read failure." });
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  const failed = (
    await screen.findByText(/Atlas couldn.t read the meeting's task progress/)
  ).closest("p");
  if (!failed) throw new Error("The failure has no line of its own");
  const asked = () => engine.calls.filter((method) => method === "meeting.history").length;
  const before = asked();

  await act(() => vi.advanceTimersByTimeAsync(5_000));
  expect(asked()).toBe(before);

  engine.handlers["meeting.history"] = history;
  await user.click(within(failed).getByRole("button", { name: "Try again" }));
  const progress = within(await screen.findByRole("region", { name: "Task progress" }));
  expect(progress.getByText("Paused at its spending limit")).toBeInTheDocument();
});

it("opens the owning meeting from a native task notification, its task's progress in view", async () => {
  const engine = meetingWithPausedTask("budget");
  const scrolled = vi.spyOn(Element.prototype, "scrollIntoView");
  let open: ((target: NotificationTarget) => void) | undefined;
  await openMainWindow({
    engine,
    served: { meetings: "engine" },
    bridge: {
      alerts: {
        deviceId: async () => "test-device",
        show: async () => true,
        onOpen: (callback) => {
          open = callback;
          return () => undefined;
        },
      },
    },
  });
  await waitFor(() => expect(open).toBeDefined());
  await engineDoes(() => open?.({ session_id: "meeting-chat", meeting_id: "buyer" }));
  await screen.findByRole("heading", { name: "Buyer call" });
  const progress = await screen.findByRole("region", { name: "Task progress" });
  await waitFor(() =>
    expect(scrolled.mock.contexts.some((shown) => (shown as Element).contains(progress))).toBe(
      true,
    ),
  );
  expect(engine.calls).not.toContain("session.resume");
  scrolled.mockRestore();
});

it("shows the protected meeting Screen and explicitly hands it back", async () => {
  const engine = meetingWithPausedTask("sign-in");
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  await user.click(await screen.findByRole("button", { name: "Sign in for task" }));
  await screen.findByRole("complementary", { name: "Screen" });
  await waitFor(() => expect(drawn[0]?.viewOnly).toBe(false));
  expect(engine.screenControl.at(-1)).toEqual({ asked: "take_over", session: "meeting-chat" });
  await user.click(screen.getByRole("button", { name: "Hand back" }));
  expect(engine.screenControl.at(-1)).toEqual({
    asked: "hand_back",
    session: "meeting-chat",
    continued: true,
  });
});

it("with Atlas's Chrome, the meeting's Screen draws nothing and says its window is open", async () => {
  const engine = meetingWithPausedTask("sign-in");
  engine.cloud.browser = "atlas_chrome";
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  await user.click(await screen.findByRole("button", { name: "Sign in for task" }));

  const computer = within(await screen.findByRole("complementary", { name: "Screen" }));
  await waitFor(() =>
    expect(computer.getByText(/Atlas's browser is open in its own/)).toBeVisible(),
  );
  expect(screen.getByText(/^Show Atlas's browser to sign in/)).toBeVisible();
  expect(drawn).toHaveLength(0);
  expect(engine.calls).not.toContain("screen.open");
});

it("shows the result when a paused meeting task continues", async () => {
  const engine = meetingWithPausedTask("budget");
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  const progress = within(await screen.findByRole("region", { name: "Task progress" }));
  expect(progress.queryByRole("spinbutton", { name: "Task allowance in dollars" })).toBeNull();
  await user.click(progress.getByRole("button", { name: "Continue task" }));
  expect(engine.requests.find((r) => r.method === "task.continue")?.params).toEqual({
    task_id: "meeting-task",
  });
  const task = engine.tasks.get("meeting-task");
  if (!task) throw new Error("Missing meeting task");
  task.status = "completed";
  task.result = "The buyer needs the quote on Friday.";
  await screen.findByText(task.result);
  expect(engine.calls).not.toContain("meeting.ask");
});

it("keeps Stop responsive while an accepted meeting question runs in the background", async () => {
  const engine = meetingWithPausedTask("budget");
  const task = engine.tasks.get("meeting-task");
  if (!task) throw new Error("Missing meeting task");
  task.status = "running";
  task.wait_reason = null;
  engine.calendar.startTask = { sessionId: "meeting-chat", taskId: "meeting-task" };
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  const question = await screen.findByRole("textbox", { name: /Ask about/ });
  await user.type(question, "Research this buyer overnight{Enter}");
  await waitFor(() => expect(engine.calls).toContain("meeting.ask"));
  const progress = within(await screen.findByRole("region", { name: "Task progress" }));
  await user.click(progress.getByRole("button", { name: "Stop this" }));
  await screen.findByText("Task stopped: stopped.", { selector: "p" });
  expect(engine.requests.filter((r) => r.method === "meeting.ask")).toHaveLength(1);
});

it("finds a time: one picked block sends the invite, with a call link", async () => {
  vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
  vi.setSystemTime(new Date(2026, 9, 12, 8, 0));
  const engine = engineWithMeeting();
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: "New meeting" }));
  const find = within(await screen.findByRole("region", { name: "Find a time" }));
  await user.type(find.getByRole("textbox", { name: "Guests" }), "elena@contoso.com{Enter}");
  await user.click(await find.findByRole("button", { name: "Tue, Oct 13, 10 am to 10:30 am" }));
  await user.click(find.getByRole("button", { name: "Send the invite" }));
  await screen.findByRole("heading", { name: "Call with elena" });
  const create = engine.requests.find((r) => r.method === "calendar.create");
  expect(create?.params).toMatchObject({
    title: "Call with elena",
    attendees: ["elena@contoso.com"],
    conference: true,
    start: new Date(2026, 9, 13, 10).toISOString(),
    end: new Date(2026, 9, 13, 10, 30).toISOString(),
  });
});

it("finds no free time when Atlas couldn't read the rep's own calendar, and says so", async () => {
  vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
  vi.setSystemTime(new Date(2026, 9, 12, 8, 0));
  const engine = engineWithMeeting();
  engine.calendar.problem =
    "Atlas couldn't read your connected calendar. Showing saved recordings.";
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: "New meeting" }));
  const find = within(await screen.findByRole("region", { name: "Find a time" }));
  expect(
    await find.findByText(
      "Atlas couldn't read your calendar, so it can't say when you're free. Set the time by hand, or try again.",
    ),
  ).toBeInTheDocument();
  expect(find.queryByRole("button", { name: /^(Mon|Tue|Wed|Thu|Fri), Oct/ })).toBeNull();
  expect(find.queryByText(/Atlas's pick/)).toBeNull();
  expect(find.queryByText("No free time this week.")).toBeNull();

  engine.calendar.problem = null;
  await user.click(find.getByRole("button", { name: "Try again" }));
  expect(
    await find.findByRole("button", { name: "Tue, Oct 13, 10 am to 10:30 am" }),
  ).toBeInTheDocument();
});

it("says when it read only part of the rep's calendar, and still shows the times it found", async () => {
  vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
  vi.setSystemTime(new Date(2026, 9, 12, 8, 0));
  const engine = engineWithMeeting();
  engine.calendar.incomplete = true;
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: "New meeting" }));
  const find = within(await screen.findByRole("region", { name: "Find a time" }));
  expect(
    await find.findByText(
      "Atlas read only part of your calendar, so a time shown free may clash. Check it before you send.",
    ),
  ).toBeInTheDocument();
  expect(
    await find.findByRole("button", { name: "Tue, Oct 13, 10 am to 10:30 am" }),
  ).toBeInTheDocument();
  expect(find.getByText(/Atlas's pick: Tue, Oct 13/)).toHaveTextContent(
    "from what Atlas could read",
  );
});

it("finds a time a week later: the arrows page the week, and Atlas's pick says where to look", async () => {
  vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
  vi.setSystemTime(new Date(2026, 9, 12, 8, 0));
  const { user } = await openMainWindow({
    engine: engineWithMeeting(),
    served: { meetings: "engine" },
  });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: "New meeting" }));
  const find = within(await screen.findByRole("region", { name: "Find a time" }));
  expect(await find.findByText(/Atlas's pick: Tue, Oct 13/)).toBeInTheDocument();
  await user.click(find.getByRole("button", { name: "Later week" }));
  expect(
    await find.findByRole("button", { name: "Mon, Oct 19, 9 am to 9:30 am" }),
  ).toBeInTheDocument();
  expect(
    find.queryByRole("button", { name: "Tue, Oct 13, 10 am to 10:30 am" }),
  ).not.toBeInTheDocument();
});

it("during a live call its page has one Record audio key, at the head's right (R98)", async () => {
  vi.setSystemTime(new Date(2026, 9, 10, 9, 30));
  const engine = engineWithMeeting();
  engine.calendar.meetings = engine.calendar.meetings.map((m) => ({ ...m, briefs_enabled: true }));
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  await screen.findByText("On now, until 10:00");
  expect(screen.getAllByRole("button", { name: "Record audio" })).toHaveLength(1);
  expect(screen.queryByText("Not recording")).toBeNull();
});

it("the recorder's reports read the calendar again only when what they say changes", async () => {
  // Live 2026-11-10: the upload queue reported the same state every 5 s, and each report read
  // every meeting from Google again.
  const engine = engineWithMeeting();
  const hearers = new Set<(state: MeetingCaptureState) => void>();
  const report = (state: MeetingCaptureState) =>
    act(() => {
      for (const hear of hearers) hear(state);
    });
  const { user } = await openMainWindow({
    engine,
    served: { meetings: "engine" },
    bridge: {
      meetings: {
        state: async () => ({ state: "idle", pending_uploads: 1 }),
        start: async () => undefined,
        stop: async () => undefined,
        onState: (hear) => {
          hearers.add(hear);
          return () => hearers.delete(hear);
        },
      },
    },
  });
  await railTo(user, "Calendar");
  await screen.findByRole("button", { name: /Open the meeting/ });
  const reads = () => engine.requests.filter((r) => r.method === "calendar.list").length;
  const before = reads();

  for (let i = 0; i < 3; i += 1) report({ state: "idle", pending_uploads: 1 });
  await settle();
  expect(reads()).toBe(before);

  report({ state: "idle", pending_uploads: 0 });
  await waitFor(() => expect(reads()).toBe(before + 1));
});

it("the Calendar's key says a recording is going on this Mac", async () => {
  const engine = engineWithMeeting();
  await openMainWindow({
    engine,
    served: { meetings: "engine" },
    bridge: {
      meetings: {
        state: async () => ({ state: "recording", meeting_id: null }),
        start: async () => undefined,
        stop: async () => undefined,
        onState: () => () => undefined,
      },
    },
  });
  await railTo(userEvent.setup(), "Calendar");
  expect(await screen.findByText("Recording on this Mac.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Stop recording" })).toBeInTheDocument();
});

it("a recording the microphone kept from starting offers the Microphone settings", async () => {
  const engine = engineWithMeeting();
  let state: MeetingCaptureState = { state: "idle" };
  const { user, computer } = await openMainWindow({
    engine,
    served: { meetings: "engine" },
    bridge: {
      meetings: {
        state: async () => state,
        start: async () => {
          state = { state: "idle", problem: MIC, needs_mic: true };
          throw new Error(MIC);
        },
        stop: async () => undefined,
        onState: () => () => undefined,
      },
    },
  });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: "Record a meeting" }));

  expect(await screen.findByText(MIC)).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Open Microphone settings" }));
  expect(computer.opened).toEqual(["mic"]);
});
