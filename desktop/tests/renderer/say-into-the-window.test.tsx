// Anything else said over Atlas's window goes into the window.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard, OnScreen, PromptSubmitParams } from "../../src/contract/generated";
import type { PageAnsweredAsk, PageAnswer, PageRef } from "../../src/renderer/api/page-ask";
import { $heard, $target } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { FakeRoutines } from "./fake-routines";
import { openMainWindow, railTo } from "./open-main-window";
import { DAN } from "./rolodex-week";

const DAN_PAGE = "people/dan-okafor.md";

const NOW = Date.UTC(2026, 9, 9, 15, 0) / 1000;

const EMAIL: ApprovalCard = {
  id: "card-email",
  session_id: "session-7",
  kind: "email.send",
  account: "rowan@example.com",
  summary: "Email to sam@globex.com: Pricing for Q4",
  status: "pending",
  lifecycle: { status: "pending" },
  edited: false,
  body: {
    kind: "email.send",
    email: {
      to: ["sam@globex.com"],
      cc: [],
      bcc: [],
      subject: "Re: Pricing for Q4",
      body: "Hi Sam,\n\nThursday at 2 works.\n\nRowan",
      thread_id: "t-pricing",
    },
  },
  proposed_at: NOW,
  click_only: false,
  yes_word: "Send",
  place: "approvals",
  category: "answer",
};

const submitted = (engine: FakeEngine) =>
  engine.requests.flatMap((request) => {
    if (request.method !== "prompt.submit") return [];
    const params = { ...(request.params as PromptSubmitParams) };
    delete params.client_message_id;
    return [params];
  });

afterEach(() => {
  vi.useRealTimers();
  $target.set(null);
  $heard.set({});
});

describe("words that go into the window are sent immediately", () => {
  it("opens a new chat and submits at once without holding for review", async () => {
    const engine = new FakeEngine();
    const { say } = await openMainWindow({ engine });

    expect(await say("Which emails went out this month?")).toEqual({
      kind: "sent",
      to: "new-chat",
    });
    await waitFor(() =>
      expect(submitted(engine).map((params) => params.text)).toEqual([
        "Which emails went out this month?",
      ]),
    );
  });
});

describe("on a page with no ask", () => {
  it("starts a new chat Atlas switches to, knowing the page and the lit card, with Back to the page", async () => {
    const engine = new FakeEngine();
    engine.cards.set(EMAIL.id, structuredClone(EMAIL));
    const { user, say } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    await screen.findByRole("region", { name: EMAIL.summary });

    expect(await say("what does this email want?")).toEqual({ kind: "sent", to: "new-chat" });

    await waitFor(() =>
      expect(submitted(engine)).toEqual([
        {
          session_id: "session-1",
          text: "what does this email want?",
          file_ids: [],
          on_screen: {
            page: "Needs you",
            card: { id: EMAIL.id, kind: "email.send", summary: EMAIL.summary },
          },
        },
      ]),
    );
    const log = await screen.findByRole("log", { name: "Messages" });
    expect(within(log).getByText("what does this email want?")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Back" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Needs you" })).toBeVisible();
  });
});

async function openChat(engine = new FakeEngine()) {
  engine.seed(
    "pipeline-chat",
    [
      ["rep", "Recap my pipeline"],
      ["atlas", "Acme renews in November; Globex stalled in legal."],
    ],
    "Pipeline recap",
  );
  const page = await openMainWindow({ engine });
  await page.user.click(await screen.findByRole("button", { name: "Pipeline recap" }));
  const log = await screen.findByRole("log", { name: "Messages" });
  await within(log).findByText("Acme renews in November; Globex stalled in legal.");
  return { ...page, engine };
}

describe("in an open chat", () => {
  it("the words are the rep's next message there, knowing the page", async () => {
    const { engine, say } = await openChat();

    expect(await say("and what about Globex?")).toEqual({ kind: "sent", to: "chat" });

    await waitFor(() =>
      expect(submitted(engine)).toEqual([
        {
          session_id: "pipeline-chat",
          text: "and what about Globex?",
          file_ids: [],
          on_screen: { page: "Pipeline recap · Chats", card: null },
        },
      ]),
    );
    const log = screen.getByRole("log", { name: "Messages" });
    expect(within(log).getByText("and what about Globex?")).toBeInTheDocument();
  });

  it("a message typed in its box carries no record of the screen", async () => {
    const { engine, user } = await openChat();

    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "and Globex?{Enter}");

    await waitFor(() =>
      expect(submitted(engine)).toEqual([
        { session_id: "pipeline-chat", text: "and Globex?", file_ids: [] },
      ]),
    );
  });

  it("while Atlas is still answering, they are a correction to the run, knowing the page", async () => {
    const { engine, say } = await openChat();
    await say("and what about Globex?");
    const run = await engine.nextRun();
    run.delta("Globex is ");

    expect(await say("only this quarter")).toEqual({ kind: "sent", to: "chat" });

    await waitFor(() => expect(submitted(engine)).toHaveLength(2));
    expect(submitted(engine)[1]).toEqual({
      session_id: "pipeline-chat",
      text: "only this quarter",
      on_screen: { page: "Pipeline recap · Chats", card: null },
    });
    const log = screen.getByRole("log", { name: "Messages" });
    expect(await within(log).findByText("only this quarter")).toBeInTheDocument();
  });
});

async function openBuyerCall() {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(new Date(2026, 9, 10, 11));
  const engine = new FakeEngine();
  engine.calendar.accounts = [{ id: "rep", address: "rep@example.com", provider: "google" }];
  engine.calendar.meetings = [
    {
      id: "buyer",
      title: "Buyer call",
      start: new Date(2026, 9, 10, 9).toISOString(),
      end: new Date(2026, 9, 10, 10).toISOString(),
      attendees: ["buyer@example.com"],
      transcript_state: "ready",
      brief_state: "absent",
      write_up_state: "absent",
    },
  ];
  engine.calendar.reply = "They pushed back on the price.";
  const page = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(page.user, "Calendar");
  await page.user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  await screen.findByRole("textbox", { name: "Ask about this call" });
  return { ...page, engine };
}

describe("on a page with its own ask", () => {
  it("a meeting's: asked there as if typed, knowing the page, and answered on the page", async () => {
    const { engine, say, compose } = await openBuyerCall();

    expect(await say("what did they push back on?")).toEqual({ kind: "sent", to: "page" });

    await waitFor(() =>
      expect(
        engine.requests.flatMap((request) =>
          request.method === "meeting.ask" ? [request.params] : [],
        ),
      ).toEqual([
        {
          meeting_id: "buyer",
          text: "what did they push back on?",
          on_screen: { page: "Buyer call · Calendar", card: null },
        },
      ]),
    );
    const answers = await screen.findByRole("region", { name: "Answers on this page" });
    expect(await within(answers).findByText("They pushed back on the price.")).toBeVisible();
    expect(await compose.replies[0]).toEqual({
      kind: "answer",
      text: "They pushed back on the price.",
    });
    expect(submitted(engine)).toEqual([]);
  });
});

describe("on a person's page, with a draft to them waiting on Needs you", () => {
  it("the words are asked in the page's ask, knowing the page; the draft isn't on it", async () => {
    const engine = new FakeEngine();
    engine.rolodexPages.fromRows([DAN]);
    if (EMAIL.body.kind !== "email.send") throw new Error("EMAIL must be email.send");
    const toDan: ApprovalCard = {
      ...EMAIL,
      id: "card-dan",
      summary: "Email to dan@acme.com: Pricing for the pilot",
      body: { kind: "email.send", email: { ...EMAIL.body.email, to: ["dan@acme.com"] } },
    };
    engine.cards.set(toDan.id, structuredClone(toDan));
    const asked: [string, string, OnScreen | undefined][] = [];
    const askAboutPage = async (
      page: PageRef,
      question: string,
      _before: readonly PageAnsweredAsk[],
      onScreen?: OnScreen,
    ): Promise<PageAnswer> => {
      asked.push([page.kind, question, onScreen]);
      return { text: "He wants the pilot price in writing.", looked: [] };
    };
    const { user, say } = await openMainWindow({ engine, sources: { askAboutPage } });
    await railTo(user, "People");
    await user.click(await screen.findByRole("tab", { name: /^Everyone/ }));
    await user.click(
      within(screen.getByRole("tabpanel")).getByRole("button", { name: /Dan Okafor/ }),
    );
    await screen.findByRole("heading", { level: 1, name: "Dan Okafor" });
    expect(screen.queryByRole("region", { name: toDan.summary })).toBeNull();

    expect(await say("what does Dan want from me?")).toEqual({ kind: "sent", to: "page" });

    await waitFor(() =>
      expect(asked).toEqual([
        ["rolodex", "what does Dan want from me?", { page: "Dan Okafor · People", card: null }],
      ]),
    );
    const answers = await screen.findByRole("region", { name: "Answers on this page" });
    expect(await within(answers).findByText("He wants the pilot price in writing.")).toBeVisible();
    expect(submitted(engine)).toEqual([]);
  });
});

async function danWithARoutine() {
  const engine = new FakeEngine();
  engine.rolodexPages.fromRows([DAN]);
  engine.pageAsks.reply = "Saved: I'll recap your pipeline every Friday at 5.";
  engine.routineSavedIn(engine.pageAsks.sessionOf({ kind: "rolodex", id: DAN_PAGE }), {
    id: "friday-pipeline",
    name: "Friday pipeline recap",
    instruction: "Recap Rowan's pipeline.",
    description: "Recaps your pipeline.",
    trigger: { kind: "schedule", cron: "0 17 * * FRI" },
    enabled: true,
    next_at: 1800000000,
    timezone: "UTC",
    runs: [],
    skipped: [],
  });
  const page = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(page.user, "People");
  await page.user.click(await screen.findByRole("tab", { name: /^Everyone/ }));
  await page.user.click(
    within(screen.getByRole("tabpanel")).getByRole("button", { name: /Dan Okafor/ }),
  );
  await screen.findByRole("heading", { level: 1, name: "Dan Okafor" });
  return { ...page, engine };
}

describe("a routine said on a person's page", () => {
  it("is asked there, and Atlas's answer confirms the routine it saves, with no card", async () => {
    const { say } = await danWithARoutine();

    expect(await say("every Friday at 5, recap my pipeline")).toEqual({ kind: "sent", to: "page" });

    const answers = await screen.findByRole("region", { name: "Answers on this page" });
    await within(answers).findByText(/every Friday at 5\./);
    expect(screen.queryByRole("region", { name: "Friday pipeline recap" })).toBeNull();
  });
});

describe("on a page whose ask is still answering", () => {
  it("words said are refused, and what the rep half typed stays in the box", async () => {
    const engine = new FakeEngine();
    engine.rolodexPages.fromRows([DAN]);
    const asked: string[] = [];
    const askAboutPage = (_page: PageRef, question: string): Promise<PageAnswer> => {
      asked.push(question);
      return new Promise(() => undefined);
    };
    const { user, say } = await openMainWindow({ engine, sources: { askAboutPage } });
    await railTo(user, "People");
    await user.click(await screen.findByRole("tab", { name: /^Everyone/ }));
    await user.click(
      within(screen.getByRole("tabpanel")).getByRole("button", { name: /Dan Okafor/ }),
    );
    await screen.findByRole("heading", { level: 1, name: "Dan Okafor" });
    expect(await say("what does Dan want from me?")).toEqual({ kind: "sent", to: "page" });
    const box = screen.getByRole("textbox", { name: /^Ask about .*, or fix this page$/ });
    await user.type(box, "and his budg");

    expect(await say("what about his budget?")).toMatchObject({
      kind: "refused",
      notice: "Atlas is still answering here.",
    });

    expect(box).toHaveValue("and his budg");
    expect(asked).toEqual(["what does Dan want from me?"]);
  });

  it("once it has answered, words said are asked, and what the rep half typed still stays", async () => {
    const engine = new FakeEngine();
    engine.rolodexPages.fromRows([DAN]);
    const asked: string[] = [];
    const askAboutPage = async (_page: PageRef, question: string): Promise<PageAnswer> => {
      asked.push(question);
      return { text: "He wants the pilot price in writing.", looked: [] };
    };
    const { user, say } = await openMainWindow({ engine, sources: { askAboutPage } });
    await railTo(user, "People");
    await user.click(await screen.findByRole("tab", { name: /^Everyone/ }));
    await user.click(
      within(screen.getByRole("tabpanel")).getByRole("button", { name: /Dan Okafor/ }),
    );
    await screen.findByRole("heading", { level: 1, name: "Dan Okafor" });
    const box = screen.getByRole("textbox", { name: /^Ask about .*, or fix this page$/ });
    await user.type(box, "and who signs");

    expect(await say("what is his title?")).toEqual({ kind: "sent", to: "page" });

    await screen.findByText("He wants the pilot price in writing.", { selector: "p" });
    expect(asked).toEqual(["what is his title?"]);
    expect(box).toHaveValue("and who signs");
  });
});

describe("a stand-in word with no card lit", () => {
  it("in a chat, answers Atlas there: “yes” is the rep's next message", async () => {
    const { engine, say } = await openChat();

    expect(await say("yes")).toEqual({ kind: "sent", to: "chat" });

    await waitFor(() =>
      expect(submitted(engine).map((sent) => [sent.text, sent.on_screen])).toEqual([
        ["yes", { page: "Pipeline recap · Chats", card: null }],
      ]),
    );
  });

  it("on a page with its own ask, is refused, and nothing is asked", async () => {
    const { engine, say } = await openBuyerCall();

    expect(await say("send it")).toMatchObject({
      kind: "refused",
      notice: "No card here for Atlas to act on.",
    });
    expect(engine.calls).not.toContain("meeting.ask");
    expect(submitted(engine)).toEqual([]);
  });
});

it("words the engine couldn't read still go into the window", async () => {
  const { engine, say } = await openChat();
  engine.reader.refusal = "The model didn't answer.";

  expect(await say("and Initech?")).toEqual({ kind: "sent", to: "chat" });

  await waitFor(() => expect(submitted(engine).map((sent) => sent.text)).toEqual(["and Initech?"]));
});

it("“Every Friday at 5, recap my pipeline” said on Routines is the first message of a new chat", async () => {
  const routines = new FakeRoutines([]);
  const engine = new FakeEngine();
  const { user, say } = await openMainWindow({ engine, sources: routines.sources });
  await railTo(user, "Routines");
  await screen.findByRole("heading", { level: 1, name: "Routines" });

  expect(await say("Every Friday at 5, recap my pipeline")).toEqual({
    kind: "sent",
    to: "new-chat",
  });

  await waitFor(() =>
    expect(submitted(engine)).toEqual([
      {
        session_id: "session-1",
        text: "Every Friday at 5, recap my pipeline",
        file_ids: [],
        on_screen: { page: "Routines", card: null },
      },
    ]),
  );
  expect(await screen.findByRole("textbox", { name: "Message Atlas" })).toBeVisible();
});

it("words nothing can take while Atlas isn't reached are left to an ordinary press", async () => {
  const engine = new FakeEngine();
  const { user, say } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  await screen.findByRole("heading", { level: 1, name: "Needs you" });
  engine.refusing = true;
  await act(async () => engine.drop());

  expect(await say("what is waiting?")).toEqual({ kind: "unhandled" });
  expect(submitted(engine)).toEqual([]);
  expect(screen.queryByRole("log", { name: "Messages" })).toBeNull();
  expect(screen.queryByText(/Atlas hasn't answered yet/)).toBeNull();
});

it("returns each spoken chat answer to its own press, without repeating the send", async () => {
  const { engine, say, compose } = await openMainWindow();
  await say("What is new today?");
  const first = await engine.nextRun();
  act(() => first.complete("A new lead."));
  expect(await compose.replies[0]).toEqual({ kind: "answer", text: "A new lead." });
  await say("What is their name?");
  const second = await engine.nextRun();
  act(() => second.complete("Ravi."));
  expect(await compose.replies[1]).toEqual({ kind: "answer", text: "Ravi." });
  expect(submitted(engine).map((params) => params.text)).toEqual([
    "What is new today?",
    "What is their name?",
  ]);
  expect(engine.requests.filter((request) => request.method === "compose.submit")).toEqual([]);
});

it("mirrors only what the chat sent the user, excluding internal work", async () => {
  const { engine, say, compose } = await openMainWindow();
  await say("When can we meet?");
  const run = await engine.nextRun();
  act(() => {
    run.thought("Check for conflicts");
    run.send("Thursday.");
    run.send("Noon is free.");
    run.complete();
  });
  expect(await compose.replies[0]).toEqual({ kind: "answer", text: "Thursday.\n\nNoon is free." });
});

it("Esc stops only the spoken chat turn, without starting a second ask", async () => {
  const { engine, say, compose } = await openMainWindow();
  await say("Find a different date");
  await engine.nextRun();
  act(() => compose.cancelReply?.());
  expect(await compose.replies[0]).toEqual({ kind: "interrupted" });
  await waitFor(() =>
    expect(engine.calls.filter((method) => method === "session.interrupt")).toHaveLength(1),
  );
  expect(submitted(engine)).toHaveLength(1);
});

it("a failed chat returns a failure without raw engine text or any duplicate submission", async () => {
  const { engine, say, compose } = await openMainWindow();
  await say("What changed?");
  const run = await engine.nextRun();
  act(() => run.fail("sensitive internal details"));
  expect(await compose.replies[0]).toEqual({ kind: "failed" });
  expect(submitted(engine)).toHaveLength(1);
});
