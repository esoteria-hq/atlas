// Find a time's "Offer these times" and a meeting's "Send the link" ask the engine to draft the
// email (calendar.offer, calendar.send_link), which answers with the card already on Approvals:
// the toast's promise holds, and no chat is started for it. Find a time's tests walk the whole
// picker, so they get longer than the default to finish on a busy machine.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";
import { openFromRail } from "./open-session";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
  vi.setSystemTime(new Date(2026, 9, 12, 8, 0));
});
afterEach(() => vi.useRealTimers());

function engineWithMeeting() {
  const engine = new FakeEngine();
  engine.calendar.accounts = [{ id: "rep", address: "rep@example.com", provider: "google" }];
  engine.calendar.meetings = [
    {
      id: "buyer",
      title: "Buyer call",
      start: new Date(2026, 9, 12, 9).toISOString(),
      end: new Date(2026, 9, 12, 10).toISOString(),
      attendees: ["buyer@example.com"],
      join_url: "https://meet.google.com/abc-defg-hij",
      transcript_state: "absent",
      brief_state: "absent",
      write_up_state: "absent",
    },
  ];
  return engine;
}

async function offerTwoTimes(user: Awaited<ReturnType<typeof openMainWindow>>["user"]) {
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: "New meeting" }));
  const find = within(await screen.findByRole("region", { name: "Find a time" }));
  await user.type(find.getByRole("textbox", { name: "Guests" }), "elena@contoso.com{Enter}");
  await user.click(await find.findByRole("button", { name: "Tue, Oct 13, 10 am to 10:30 am" }));
  await user.click(find.getByRole("button", { name: "Wed, Oct 14, 11 am to 11:30 am" }));
  await user.click(find.getByRole("button", { name: "Offer these times" }));
  return find;
}

it("offers two picked times: the engine drafts the email, and it waits on Approvals", async () => {
  const engine = engineWithMeeting();
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

  await offerTwoTimes(user);

  expect(
    await screen.findByText(
      "Atlas drafted the email offering elena those times. It waits in Needs you for your yes.",
    ),
  ).toBeInTheDocument();
  const offer = engine.requests.find((r) => r.method === "calendar.offer");
  expect(offer?.params).toEqual({
    guests: ["elena@contoso.com"],
    blocks: [
      {
        start: new Date(2026, 9, 13, 10).toISOString(),
        end: new Date(2026, 9, 13, 10, 30).toISOString(),
      },
      {
        start: new Date(2026, 9, 14, 11).toISOString(),
        end: new Date(2026, 9, 14, 11, 30).toISOString(),
      },
    ],
    duration_minutes: 30,
    connection_id: "rep",
  });
  expect(engine.requests.filter((r) => r.method === "calendar.create")).toHaveLength(0);
  // The rep stays on the calendar, Find a time closed; the card is already on Approvals.
  expect(screen.getByRole("heading", { level: 1, name: /October 2026/ })).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "Find a time" })).toBeNull();
  await railTo(user, /^Needs you/);
  expect(await screen.findByDisplayValue("Times for a 30-minute call")).toBeInTheDocument();
}, 15_000);

it("with several guests the rep may name one to pick the time for everyone", async () => {
  const engine = engineWithMeeting();
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: "New meeting" }));
  const find = within(await screen.findByRole("region", { name: "Find a time" }));
  await user.type(find.getByRole("textbox", { name: "Guests" }), "elena@contoso.com{Enter}");
  await user.type(find.getByRole("textbox", { name: "Guests" }), "raj@contoso.com{Enter}");
  await user.click(await find.findByRole("button", { name: "Tue, Oct 13, 10 am to 10:30 am" }));
  await user.click(find.getByRole("button", { name: "Wed, Oct 14, 11 am to 11:30 am" }));

  const picks = find.getByRole("combobox", { name: "Who picks the time" });
  expect(picks).toHaveValue("");
  await user.selectOptions(picks, "elena@contoso.com");
  await user.click(find.getByRole("button", { name: "Offer these times" }));

  await screen.findByText(/It waits in Needs you for your yes/);
  const offer = engine.requests.find((r) => r.method === "calendar.offer");
  expect(offer?.params).toMatchObject({
    guests: ["elena@contoso.com", "raj@contoso.com"],
    decides_for_group: "elena@contoso.com",
  });
}, 15_000);

it("offering times starts no chat: the chat the rep has open stays as it was", async () => {
  const engine = engineWithMeeting();
  engine.seed(
    "today",
    [
      ["rep", "What's on today?"],
      ["atlas", "Two calls."],
    ],
    "Today",
  );
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await openFromRail("Today");
  const opened = await screen.findByRole("log", { name: "Messages" });
  await waitFor(() => expect(opened).toHaveTextContent("Two calls."));

  await offerTwoTimes(user);
  await screen.findByText(/It waits in Needs you for your yes/);

  expect(engine.calls).not.toContain("session.create");
  expect(engine.calls).not.toContain("prompt.submit");
  await openFromRail("Today");
  const log = await screen.findByRole("log", { name: "Messages" });
  expect(log).toHaveTextContent("Two calls.");
  expect(engine.requests.filter((r) => r.method === "session.resume")).toHaveLength(1);
}, 15_000);

it("an offer the engine refuses says why, and Find a time stays open", async () => {
  const engine = engineWithMeeting();
  engine.calendar.draftRefusal = "One of these times has already started: pick times ahead.";
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

  const find = await offerTwoTimes(user);

  expect(
    await find.findByText("One of these times has already started: pick times ahead."),
  ).toBeInTheDocument();
  expect(screen.queryByText(/It waits in Needs you/)).toBeNull();
  expect(find.getByRole("button", { name: "Offer these times" })).toBeEnabled();
}, 15_000);

it("sends a meeting's link: the engine drafts the email for the person picked", async () => {
  const engine = engineWithMeeting();
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");

  await user.click(await screen.findByRole("button", { name: "Send the link" }));
  await user.type(
    screen.getByRole("textbox", { name: "Email to send the link to" }),
    "raj@acme.com{Enter}",
  );

  expect(
    await screen.findByText(
      "Atlas drafted the email with the link to Buyer call. It waits in Needs you for your yes.",
    ),
  ).toBeInTheDocument();
  const send = engine.requests.find((r) => r.method === "calendar.send_link");
  expect(send?.params).toEqual({ meeting_id: "buyer", people: ["raj@acme.com"] });
  expect(engine.calls).not.toContain("prompt.submit");
  await railTo(user, /^Needs you/);
  expect(await screen.findByDisplayValue("Link for Buyer call")).toBeInTheDocument();
});

it("the card to book the time a guest picked says it adds a call link", async () => {
  const engine = engineWithMeeting();
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await offerTwoTimes(user);
  await screen.findByText(/It waits in Needs you for your yes/);
  const [offered] = engine.cards.values();
  if (!offered) throw new Error("No offer card");

  engine.waiting({
    ...offered,
    id: "booking",
    kind: "calendar.change",
    summary: "Invite elena@contoso.com: Call with elena, Wed, Oct 14, 11:00 am to 11:30 am EDT",
    email: null,
    calendar: {
      action: "create",
      title: "Call with elena",
      start: new Date(2026, 9, 14, 11).toISOString(),
      end: new Date(2026, 9, 14, 11, 30).toISOString(),
      attendees: ["elena@contoso.com"],
      location: "",
      description: "",
      response: null,
      conference: true,
    },
  });
  await railTo(user, /^Needs you/);

  expect(await screen.findByText("A call link is added")).toBeInTheDocument();
}, 15_000);
