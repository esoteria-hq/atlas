// Find a time reads the guests' calendars from the engine (calendar.free_busy): their busy times
// keep the blocks and Atlas's pick clear, and a guest Atlas can't see is named. Atlas's pick is lit
// only until the user picks a time of their own.
import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { eventually } from "./eventually";
import { FakeEngine } from "./fake-engine";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo } from "./open-main-window";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
  vi.setSystemTime(new Date(2026, 9, 12, 8, 0));
});
afterEach(() => vi.useRealTimers());

const at = (day: number, hour: number) => new Date(2026, 9, day, hour).toISOString();

function engineWithCalendar() {
  const engine = new FakeEngine();
  engine.calendar.accounts = [{ id: "rep", address: "rep@example.com", provider: "google" }];
  return engine;
}

async function findATime(engine: FakeEngine, ...guests: string[]) {
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: "New meeting" }));
  const find = within(await screen.findByRole("region", { name: "Find a time" }));
  // Pasted, not typed: each typed letter redraws the whole week, which crawls on a busy machine.
  for (const guest of guests) {
    await user.click(find.getByRole("textbox", { name: "Guests" }));
    await user.paste(guest);
    await user.keyboard("{Enter}");
  }
  return find;
}

it("keeps clear of a guest's busy time, and Atlas's pick says they're free", async () => {
  const engine = engineWithCalendar();
  engine.calendar.guestBusy.set("elena@contoso.com", [{ start: at(13, 10), end: at(13, 11) }]);

  const find = await findATime(engine, "elena@contoso.com");

  expect(await find.findByText(/Atlas's pick: Tue, Oct 13, 11:30 am/)).toHaveTextContent(
    "and elena is free",
  );
  expect(find.queryByRole("button", { name: "Tue, Oct 13, 10 am to 10:30 am" })).toBeNull();
  expect(find.getByText("Your free times, clear of elena's calendar too.")).toBeInTheDocument();
  const read = engine.requests.filter((r) => r.method === "calendar.free_busy").at(-1);
  expect(read?.params).toMatchObject({
    attendees: ["elena@contoso.com"],
    connection_id: "rep",
    start: new Date(2026, 9, 12).toISOString(),
  });
});

it("names a guest whose calendar Atlas can't see, and vouches only for those it can", async () => {
  const engine = engineWithCalendar();
  engine.calendar.guestBusy.set("elena@contoso.com", []);

  const find = await findATime(engine, "elena@contoso.com", "raj@acme.com");

  expect(
    await find.findByText(
      "Your free times, clear of elena's calendar too. Atlas can't see raj's calendar.",
    ),
  ).toBeInTheDocument();
  const pick = await find.findByText(/Atlas's pick: /);
  expect(pick).toHaveTextContent("and elena is free");
  expect(pick).not.toHaveTextContent("raj");
});

it("keeps clear of the rep's busy times on their other calendars", async () => {
  const engine = engineWithCalendar();
  engine.calendar.otherBusy = [{ start: at(13, 10), end: at(13, 11) }];

  const find = await findATime(engine);

  expect(
    await find.findByRole("button", { name: "Tue, Oct 13, 11:30 am to 12 pm" }),
  ).toBeInTheDocument();
  expect(find.queryByRole("button", { name: "Tue, Oct 13, 10 am to 10:30 am" })).toBeNull();
});

it("says the read was partial when one of the rep's calendars couldn't say when it is busy", async () => {
  const engine = engineWithCalendar();
  engine.calendar.busyProblems = [
    "the calendar Team: Google couldn't say when it is busy (internalError), so these free times may overlap its events.",
  ];

  const find = await findATime(engine);

  expect(
    await find.findByText(
      "Atlas read only part of your calendar, so a time shown free may clash. Check it before you send.",
    ),
  ).toBeInTheDocument();
  expect(await find.findByText(/Atlas's pick: /)).toHaveTextContent("from what Atlas could read");
});

it("counts a meeting the rep declined as free time, as free/busy does, and doesn't draw it", async () => {
  const engine = engineWithCalendar();
  engine.calendar.meetings = [
    {
      id: "weekly",
      title: "Weekly sync",
      start: at(13, 10),
      end: at(13, 11),
      attendees: ["rep@example.com", "lead@example.com"],
      declined: true,
      transcript_state: "absent",
      brief_state: "absent",
      write_up_state: "absent",
    },
    {
      id: "buyer",
      title: "Buyer call",
      start: at(13, 14),
      end: at(13, 15),
      attendees: ["rep@example.com", "buyer@example.com"],
      transcript_state: "absent",
      brief_state: "absent",
      write_up_state: "absent",
    },
  ];

  const find = await findATime(engine);

  expect(
    await find.findByRole("button", { name: "Tue, Oct 13, 10 am to 10:30 am" }),
  ).toBeInTheDocument();
  expect(find.queryByRole("button", { name: "Tue, Oct 13, 2 pm to 2:30 pm" })).toBeNull();
  expect(find.getByText("Buyer call")).toBeInTheDocument();
  expect(find.queryByText("Weekly sync")).toBeNull();
});

it("searches the Rolodex as the user types who, and adds the person they pick by their address", async () => {
  const engine = engineWithCalendar();
  engine.calendar.meetings = [
    {
      id: "adam",
      title: "Adam call",
      start: at(13, 14),
      end: at(13, 15),
      attendees: ["adam@price.com"],
      transcript_state: "absent",
      brief_state: "absent",
      write_up_state: "absent",
    },
  ];
  for (const [path, name, email] of [
    ["people/adam-price.md", "Adam Price", "adam@price.com"],
    ["people/rowan-holland.md", "Rowan Holland", "rowan@example.com"],
  ] as const)
    engine.rolodexPages.add(pageOf(entryOf({ path, name, emails: [email] })));

  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: "New meeting" }));
  const find = within(await screen.findByRole("region", { name: "Find a time" }));
  expect(await find.findByRole("button", { name: "Adam Price" })).toBeInTheDocument();

  await user.click(find.getByRole("textbox", { name: "Guests" }));
  await user.paste("rowa");

  const rowan = await find.findByRole("button", { name: "Rowan Holland" });
  expect(find.queryByRole("button", { name: "Adam Price" })).toBeNull();
  await user.click(rowan);
  expect(find.getByRole("button", { name: "Remove Rowan Holland" })).toBeInTheDocument();
  expect(find.getByRole("textbox", { name: "Guests" })).toHaveValue("");
  const read = engine.requests.filter((r) => r.method === "calendar.free_busy").at(-1);
  expect(read?.params).toMatchObject({ attendees: ["rowan@example.com"] });
});

it("adds the person part of an address finds on Enter, and a whole address as typed", async () => {
  const engine = engineWithCalendar();
  engine.calendar.meetings = [
    {
      id: "nina",
      title: "Nina call",
      start: at(13, 14),
      end: at(13, 15),
      attendees: ["nina@fabrikam.com"],
      transcript_state: "absent",
      brief_state: "absent",
      write_up_state: "absent",
    },
  ];
  engine.rolodexPages.add(
    pageOf(
      entryOf({ path: "people/nina-patel.md", name: "Nina Patel", emails: ["nina@fabrikam.com"] }),
    ),
  );
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: "New meeting" }));
  const find = within(await screen.findByRole("region", { name: "Find a time" }));
  await find.findByRole("button", { name: "Nina Patel" });
  for (const typed of ["nina@fab", "raj@fabrikam.com"]) {
    await user.click(find.getByRole("textbox", { name: "Guests" }));
    await user.paste(typed);
    await user.keyboard("{Enter}");
  }

  expect(await find.findByRole("button", { name: "Remove Nina Patel" })).toBeInTheDocument();
  expect(find.getByRole("button", { name: "Remove raj@fabrikam.com" })).toBeInTheDocument();
  expect(find.queryByRole("button", { name: "Remove nina@fab" })).toBeNull();
});

it("clears the field on Enter when the name typed is a guest already, adding nobody", async () => {
  const engine = engineWithCalendar();
  engine.rolodexPages.add(
    pageOf(
      entryOf({
        path: "people/rowan-holland.md",
        name: "Rowan Holland",
        emails: ["rowan@example.com"],
      }),
    ),
  );

  const find = await findATime(engine, "rowa", "rowa");

  expect(await find.findByRole("button", { name: "Remove Rowan Holland" })).toBeInTheDocument();
  await eventually(() => expect(find.getByRole("textbox", { name: "Guests" })).toHaveValue(""));
  expect(find.queryByRole("button", { name: "Remove rowa" })).toBeNull();
});

it("still suggests people for typed words once four guests are in", async () => {
  const engine = engineWithCalendar();
  engine.rolodexPages.add(
    pageOf(
      entryOf({
        path: "people/rowan-holland.md",
        name: "Rowan Holland",
        emails: ["rowan@example.com"],
      }),
    ),
  );
  const find = await findATime(engine, "a@x.test", "b@x.test", "c@x.test", "d@x.test");

  fireEvent.change(find.getByRole("textbox", { name: "Guests" }), { target: { value: "rowa" } });

  expect(await find.findByRole("button", { name: "Rowan Holland" })).toBeInTheDocument();
});

it("adds the Rolodex's best match on Enter, waiting for the Rolodex when it hasn't answered yet", async () => {
  const engine = engineWithCalendar();
  engine.rolodexPages.add(
    pageOf(
      entryOf({
        path: "people/rowan-holland.md",
        name: "Rowan Holland",
        emails: ["rowan@example.com"],
      }),
    ),
  );
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: "New meeting" }));
  const find = within(await screen.findByRole("region", { name: "Find a time" }));
  const answer = engine.rolodexPages.holdAnswers();

  await user.click(find.getByRole("textbox", { name: "Guests" }));
  await user.paste("rowa");
  await user.keyboard("{Enter}");
  answer();

  expect(await find.findByRole("button", { name: "Remove Rowan Holland" })).toBeInTheDocument();
  expect(find.queryByRole("button", { name: "Remove rowa" })).toBeNull();
  expect(find.getByRole("textbox", { name: "Guests" })).toHaveValue("");
  const read = engine.requests.filter((r) => r.method === "calendar.free_busy").at(-1);
  expect(read?.params).toMatchObject({ attendees: ["rowan@example.com"] });
});

it("lights Atlas's pick only until the user picks a time, then only the times they picked", async () => {
  const user = userEvent.setup();
  const find = await findATime(engineWithCalendar());
  const week = await find.findByRole("group", { name: "Free times" });
  const lit = () => [...week.querySelectorAll(".dotlight")].map((l) => l.textContent);
  expect(await find.findByText(/Atlas's pick: Tue, Oct 13, 10 am/)).toBeInTheDocument();
  expect(lit()).toEqual(["10 am"]);

  const wed = find.getByRole("button", { name: "Wed, Oct 14, 2 pm to 2:30 pm" });
  await user.click(wed);
  expect(lit()).toEqual(["2 pm"]);

  await user.click(wed);
  expect(lit()).toEqual(["10 am"]);

  await user.click(find.getByRole("button", { name: "Tue, Oct 13, 10 am to 10:30 am" }));
  await user.click(wed);
  expect(lit()).toEqual(["10 am", "2 pm"]);
});
