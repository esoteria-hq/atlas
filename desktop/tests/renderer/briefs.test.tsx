// Retained engine briefs appear on Home and open in the document reader.
import { screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { publishedFile } from "./fake-atlas-work";
import { openMainWindow, searchTo } from "./open-main-window";
import type { MainWindowPage } from "../../src/preload/bridge";
import { dayKeyOf } from "../../src/renderer/lib/time";

afterEach(() => vi.useRealTimers());

it("opens the engine morning brief from Home and stamps it read", async () => {
  const engine = new FakeEngine();
  engine.documents.set("morning-doc", {
    id: "morning-doc",
    kind: "morning",
    title: "Morning brief",
    for_date: dayKeyOf(new Date()),
    created_at: Date.now() / 1000,
    task_id: "brief-task",
    skill_id: "personal:morning-brief",
    skill_version: "version",
    body: "# First move\nCall Acme today.",
    read_at: null,
  });
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  // Home's Today lists it as its first row; a press reads it.
  const wrote = await screen.findByRole("region", { name: "Today" });
  await user.click(await within(wrote).findByRole("button", { description: /^Morning brief/ }));
  expect((await screen.findAllByText("Call Acme today.")).length).toBeGreaterThan(0);
  expect(engine.calls).toContain("document.get");
  expect(engine.calls).toContain("document.read");
});

it("changes morning delivery time through the engine settings", async () => {
  const engine = new FakeEngine();
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  const { railTo } = await import("./open-main-window");
  await railTo(user, "Routines");
  const input = await screen.findByLabelText("Morning brief time");
  // R64: the zone in its own words, never a raw zone id.
  expect(document.querySelector("main")?.textContent ?? "").not.toMatch(/[A-Z][a-z]+\/[A-Z]/);
  const { fireEvent } = await import("@testing-library/react");
  fireEvent.change(input, { target: { value: "07:15" } });
  await user.click(screen.getByRole("button", { name: "Save" }));
  expect(
    engine.requests.some(
      (r) =>
        r.method === "brief.configure" &&
        (r.params as { morning_time?: string }).morning_time === "07:15",
    ),
  ).toBe(true);
});

it("opens retained preparation and write-up on the meeting page", async () => {
  // A fixed morning, so the meeting an hour on is on today's Calendar whatever the hour.
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 9, 10, 8));
  const engine = new FakeEngine();
  const start = new Date(2026, 9, 10, 9).toISOString();
  engine.calendar.accounts = [{ id: "rep", address: "rep@example.com", provider: "google" }];
  engine.calendar.meetings = [
    {
      id: "buyer",
      title: "Buyer call",
      start,
      end: new Date(2026, 9, 10, 10).toISOString(),
      attendees: ["buyer@example.com"],
      transcript_state: "ready",
      briefs_enabled: true,
      brief_state: "ready",
      brief_id: "pre-doc",
      write_up_state: "ready",
      write_up_id: "post-doc",
    },
  ];
  for (const kind of ["pre", "post"] as const)
    engine.documents.set(kind + "-doc", {
      id: kind + "-doc",
      kind,
      title: kind === "pre" ? "Buyer preparation" : "Buyer write-up",
      for_date: start.slice(0, 10),
      created_at: Date.now() / 1000,
      meeting_id: "buyer",
      starts_at: start,
      task_id: kind + "-task",
      skill_id: "bundled:meeting-brief",
      skill_version: "version",
      body:
        kind === "pre" ? "Ask about the decision process." : "Buyer requested the quote on Friday.",
      read_at: null,
    });
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  const { railTo } = await import("./open-main-window");
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  await screen.findByRole("button", { name: "Record audio" });
  // By moment (option B): before the call the brief shows, and a write-up already in shows too.
  await screen.findByText("Ask about the decision process.");
  await screen.findByText("Buyer requested the quote on Friday.");
  expect(
    engine.requests.filter((r) => r.method === "document.get").map((r) => r.params),
  ).toContainEqual({ id: "post-doc" });
});

it("Documents over the engine says how long each kind stays in the list", async () => {
  const engine = new FakeEngine();
  engine.documents.set("morning-doc", {
    id: "morning-doc",
    kind: "morning",
    title: "Morning brief",
    for_date: dayKeyOf(new Date()),
    created_at: Date.now() / 1000,
    task_id: "brief-task",
    skill_id: "personal:morning-brief",
    skill_version: "version",
    body: "# First move\nCall Acme today.",
    read_at: null,
  });
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await screen.findByRole("region", { name: "Today" });
  await searchTo(user, "Documents");
  // Folded at the page's foot until asked (REDESIGN-R5 15).
  const fold = await screen.findByRole("button", { name: "How long documents stay" });
  expect(fold).toHaveAttribute("aria-expanded", "false");
  await user.click(fold);
  expect(fold).toHaveAttribute("aria-expanded", "true");
  expect(
    await screen.findByText(
      "Briefs, routine reports and what Atlas made on its own stay seven days, documents from your chats thirty days, and a meeting's brief and write-up until the day after it. Every meeting stays on your Calendar.",
    ),
  ).toBeVisible();
  expect(screen.queryByText(/Your recent briefs/)).toBeNull();
});

it("a document Atlas made in a chat is in Documents, read, and opens with its preview, Download and Open the chat", async () => {
  const engine = new FakeEngine();
  const file = publishedFile(engine, "chat-task", "Territory plan.md");
  file.session_id = "chat-q4";
  const made = Date.now() / 1000;
  engine.documents.set(file.id, {
    id: file.id,
    kind: "document",
    title: "Territory plan.md",
    for_date: dayKeyOf(new Date()),
    created_at: made,
    task_id: "chat-task",
    body: "",
    made_in: "Planning Q4",
    read_at: made,
    file_id: file.id,
  });
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await user.keyboard("{Meta>}k{/Meta}");
  await user.type(screen.getByRole("combobox", { name: "Search" }), "Documents");
  await user.keyboard("{Enter}");

  const tabs = await screen.findByRole("tablist", { name: "Kinds of document" });
  expect(within(tabs).getByRole("tab", { name: "From your chats 1" })).toBeVisible();
  // Made today, it is one of today's rows (R101), its kind in its description (R136), the chat it
  // came from under its title.
  const today = screen.getByRole("region", { name: "Today" });
  const tile = within(today).getByRole("button", { name: /Territory plan\.md/ });
  expect(tile).toHaveAccessibleDescription(/from your chats/i);
  expect(tile).toHaveTextContent("Planning Q4");
  await user.click(tile);
  // Its preview, as beside the chat, with Download and the way back to its chat.
  expect(await screen.findByText("bytes of Territory plan.md")).toBeVisible();
  expect(screen.getByRole("button", { name: /Download/ })).toBeVisible();
  // Documents leave the list only by time: no Remove here.
  expect(screen.queryByRole("button", { name: /Remove file/ })).toBeNull();
  await user.click(screen.getByRole("button", { name: /Open the chat/ }));
  expect(engine.calls).toContain("document.get");
  // Read since it was made: Home's Atlas wrote never lists it.
  expect(screen.queryByRole("region", { name: "Today" })).toBeNull();
});

it("a file a routine made is an unread Routine report, on Home too, and opens with Open the routine", async () => {
  const engine = new FakeEngine();
  const file = publishedFile(engine, "pipeline-run", "Pipeline check.md");
  engine.documents.set(file.id, {
    id: file.id,
    kind: "routine",
    title: "Pipeline check.md",
    for_date: dayKeyOf(new Date()),
    created_at: Date.now() / 1000,
    task_id: "pipeline-run",
    body: "",
    made_in: "Pipeline check",
    read_at: null,
    file_id: file.id,
    routine_id: "pipeline",
  });
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  const wrote = await screen.findByRole("region", { name: "Today" });
  await user.click(await within(wrote).findByRole("button", { name: /Pipeline check\.md/ }));
  // Its preview, where it came from and the way to its routine; it is no chat's.
  expect(await screen.findByText("bytes of Pipeline check.md")).toBeVisible();
  expect(screen.getByText("Routine report · Pipeline check")).toBeVisible();
  expect(screen.getByRole("button", { name: /Download/ })).toBeVisible();
  expect(screen.queryByRole("button", { name: /Open the chat/ })).toBeNull();
  expect(engine.calls).toContain("document.read");
  await user.click(screen.getByRole("button", { name: /Open the routine/ }));
  expect(await screen.findByRole("heading", { level: 1, name: "Routines" })).toBeVisible();
});

it("a brief shows what it was written from in the reader, never on its tile", async () => {
  const engine = new FakeEngine();
  engine.documents.set("morning-doc", {
    id: "morning-doc",
    kind: "morning",
    title: "Your Friday brief",
    for_date: dayKeyOf(new Date()),
    created_at: Date.now() / 1000,
    task_id: "brief-task",
    skill_id: "personal:morning-brief",
    skill_version: "version",
    body: "# First move\nCall Acme today.",
    read_at: Date.now() / 1000,
    sources: [
      { title: "Re: Acme renewal", detail: "Priya Shah" },
      { title: "Globex renewal call", detail: "Fri 9 Oct, 2:30 pm" },
      { title: "Acme pilot", detail: "Contract Sent" },
    ],
    more_sources: 1,
  });
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await user.keyboard("{Meta>}k{/Meta}");
  await user.type(screen.getByRole("combobox", { name: "Search" }), "Documents");
  await user.keyboard("{Enter}");
  const today = await screen.findByRole("region", { name: "Today" });
  const tile = within(today).getByRole("button", { name: /Your Friday brief/ });
  expect(tile).not.toHaveTextContent(/Sources|Re: Acme renewal/);
  await user.click(tile);
  const sources = await screen.findByRole("region", { name: "Recorded sources" });
  expect(sources).toHaveTextContent("Re: Acme renewal, Priya Shah");
  expect(sources).toHaveTextContent("Globex renewal call, Fri 9 Oct, 2:30 pm");
  expect(sources).toHaveTextContent("Acme pilot, Contract Sent");
});

/** An unread routine report made `minutesAgo`, from the routine named `routine`. */
function report(engine: FakeEngine, name: string, routine: string, minutesAgo: number) {
  const file = publishedFile(engine, `${routine}-run`, name);
  engine.documents.set(file.id, {
    id: file.id,
    kind: "routine",
    title: name,
    for_date: dayKeyOf(new Date()),
    created_at: Date.now() / 1000 - minutesAgo * 60,
    task_id: `${routine}-run`,
    body: "",
    made_in: routine,
    read_at: null,
    file_id: file.id,
    routine_id: routine,
  });
}

it("Home's Today's output lists the six newest unread, two of one kind as well, then how many more", async () => {
  // Noon: in the minutes after midnight the older reports were yesterday's, and Today left them out.
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 9, 10, 12));
  const engine = new FakeEngine();
  report(engine, "Pipeline check.md", "Pipeline check", 1);
  report(engine, "Renewals.md", "Renewals", 2);
  report(engine, "Hiring signals.md", "Hiring signals", 3);
  report(engine, "Quiet deals.md", "Quiet deals", 4);
  report(engine, "Older.md", "Older", 5);
  report(engine, "Oldest.md", "Oldest", 6);
  report(engine, "Earliest.md", "Earliest", 7);
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  const wrote = await screen.findByRole("region", { name: "Today" });
  const shown = () =>
    within(wrote)
      .getAllByRole("button", { name: /\.md, unread$/ })
      .map((row) => row.getAttribute("aria-label"));
  expect(shown()).toEqual([
    "Pipeline check.md, unread",
    "Renewals.md, unread",
    "Hiring signals.md, unread",
    "Quiet deals.md, unread",
    "Older.md, unread",
    "Oldest.md, unread",
  ]);
  await user.click(within(wrote).getByRole("button", { name: /^1 more today/ }));
  expect(shown()).toHaveLength(7);
});

it("Documents shows today's three newest as tiles and lists the rest of today below them", async () => {
  const engine = new FakeEngine();
  report(engine, "Pipeline check.md", "Pipeline check", 1);
  report(engine, "Renewals.md", "Renewals", 2);
  report(engine, "Hiring signals.md", "Hiring signals", 3);
  report(engine, "Quiet deals.md", "Quiet deals", 4);
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await user.keyboard("{Meta>}k{/Meta}");
  await user.type(screen.getByRole("combobox", { name: "Search" }), "Documents");
  await user.keyboard("{Enter}");
  const tiles = await screen.findByRole("region", { name: "Today" });
  expect(
    within(tiles)
      .getAllByRole("button")
      .map((tile) => tile.textContent),
  ).toEqual([
    expect.stringContaining("Pipeline check.md"),
    expect.stringContaining("Renewals.md"),
    expect.stringContaining("Hiring signals.md"),
  ]);
  const rest = screen.getByRole("region", { name: "Earlier today" });
  expect(within(rest).getByRole("button", { name: /Quiet deals\.md/ })).toBeVisible();
});

it("a meeting offer's Open brief opens the meeting on its brief", async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 9, 10, 8, 58));
  const engine = new FakeEngine();
  const start = new Date(2026, 9, 10, 9).toISOString();
  engine.calendar.accounts = [{ id: "rep", address: "rep@example.com", provider: "google" }];
  engine.calendar.meetings = [
    {
      id: "buyer",
      title: "Buyer call",
      start,
      end: new Date(2026, 9, 10, 10).toISOString(),
      attendees: ["buyer@example.com"],
      transcript_state: "absent",
      briefs_enabled: true,
      brief_state: "ready",
      brief_id: "pre-doc",
      write_up_state: "absent",
    },
  ];
  engine.documents.set("pre-doc", {
    id: "pre-doc",
    kind: "pre",
    title: "Buyer preparation",
    for_date: start.slice(0, 10),
    created_at: Date.now() / 1000,
    meeting_id: "buyer",
    starts_at: start,
    task_id: "pre-task",
    skill_id: "bundled:meeting-brief",
    skill_version: "version",
    body: "Ask about the decision process.",
    read_at: null,
  });
  let destination: MainWindowPage | null = { section: "meeting", id: "buyer", tab: "brief" };
  await openMainWindow({
    engine,
    served: { meetings: "engine" },
    bridge: {
      mainWindow: {
        isFullScreen: async () => false,
        onFullScreen: () => () => undefined,
        isShown: async () => true,
        onShown: () => () => undefined,
        takeNavigation: async () => {
          const page = destination;
          destination = null;
          return page;
        },
        onNavigate: () => () => undefined,
      },
    },
  });

  expect(await screen.findByRole("heading", { level: 1, name: "Buyer call" })).toBeInTheDocument();
  await screen.findByText("Ask about the decision process.");
});
