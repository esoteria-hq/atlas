// Catching up: a dropped connection, a restarted engine, and a session open on two computers.
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { HistoryPart } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { FakeSocket } from "./fake-socket";
import { signIn } from "./open-main-window";
import {
  sessionLog,
  engineDoes,
  openSessionPage,
  openFromRail,
  said,
  sessionCalls,
} from "./open-session";

/** A message Atlas sent, as session.history keeps it. */
const sent = (callId: string, content: string): HistoryPart => ({
  kind: "message",
  tool_call_id: callId,
  type: "text",
  content,
  images: [],
  attachment: null,
  voice_memo: false,
});

/** The window's socket is open again: no banner says Atlas is out of reach. */
const reconnected = (engine: FakeEngine) =>
  waitFor(() => {
    // R191 (merge B2): a short drop shows no banner at all, so the window's newest socket being
    // open is what says it is back.
    expect(engine.sockets.at(-1)?.readyState).toBe(FakeSocket.OPEN);
    expect(screen.queryByRole("status", { name: "Reconnecting" })).not.toBeInTheDocument();
    expect(screen.queryByRole("status", { name: "Connecting" })).not.toBeInTheDocument();
  });

describe("catching up", () => {
  it("a connection dropped mid-reply catches up when it's back: the reply carries on, nothing twice", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Hi{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.delta("Hel"));

    await engineDoes(() => engine.drop());
    // R191 (merge B2): a drop healed inside 2 s says nothing in the top bar.
    expect(screen.queryByRole("status", { name: "Reconnecting" })).not.toBeInTheDocument();
    await engineDoes(() => run.delta("lo, "));
    await reconnected(engine);
    await waitFor(() => expect(said()).toEqual(["youHi", "atlasHello,"]));
    await engineDoes(() => run.delta("Dana."));
    await engineDoes(() => run.complete());

    expect(said()).toEqual(["youHi", "atlasHello, Dana."]);
    expect(within(sessionLog()).queryByRole("alert")).not.toBeInTheDocument();
    expect(sessionCalls(engine)).toEqual([
      "session.create",
      "prompt.submit",
      "session.events.since",
    ]);
    await user.type(messageBox(), "Still there?{Enter}");
    expect((await engine.nextRun()).sessionId).toBe(run.sessionId);
  });

  it("when the engine no longer has everything missed, the session reloads with the reply so far", async () => {
    const engine = new FakeEngine({ replayEvents: 2 });
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Count to five{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.delta("One, "));

    // The socket dialled again stays opening until all three are sent: the app redials after a
    // wait at random (up to 250 ms), and one back sooner misses fewer than the engine keeps.
    const letOpen = engine.holdOpening();
    await engineDoes(() => engine.drop());
    for (const word of ["two, ", "three, ", "four, "]) await engineDoes(() => run.delta(word));
    await engineDoes(letOpen);
    await reconnected(engine);
    await waitFor(() =>
      expect(sessionCalls(engine).slice(2)).toEqual([
        "session.events.since",
        "session.resume",
        "session.history",
      ]),
    );
    await waitFor(() =>
      expect(said()).toEqual(["youCount to five", "atlasOne, two, three, four,"]),
    );
    await engineDoes(() => run.delta("five."));
    await engineDoes(() => run.complete());

    expect(said()).toEqual(["youCount to five", "atlasOne, two, three, four, five."]);
    expect(within(sessionLog()).queryByRole("alert")).not.toBeInTheDocument();
  });

  it("a chat that couldn't reload after a drop too long to replay says it may be out of date, then refreshes once Atlas is back", async () => {
    const engine = new FakeEngine({ replayEvents: 2 });
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Count to five{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.delta("One, "));
    // The reload's first read is cut off, and Atlas stays out of reach for a while.
    const resume = engine.handlers["session.resume"];
    engine.handlers["session.resume"] = (_params, { socket }) => {
      engine.handlers["session.resume"] = resume;
      engine.refusing = true;
      socket.lose();
    };

    // The socket dialled again stays opening until all three are sent: the app redials after a
    // wait at random (up to 250 ms), and one back sooner misses fewer than the engine keeps.
    const letOpen = engine.holdOpening();
    await engineDoes(() => engine.drop());
    for (const word of ["two, ", "three, ", "four, "]) await engineDoes(() => run.delta(word));
    await engineDoes(letOpen);
    const line = await screen.findByRole("status", { name: "Out of date" });
    expect(line).toHaveTextContent(
      // R192: R147's words.
      "This may be out of date.",
    );

    engine.refusing = false;
    await waitFor(() =>
      expect(screen.queryByRole("status", { name: "Out of date" })).not.toBeInTheDocument(),
    );
    await waitFor(() =>
      expect(said()).toEqual(["youCount to five", "atlasOne, two, three, four,"]),
    );
  });

  // The real-app run 2026-11-10-18-51-52-20 showed a second line under it: "Atlas couldn't read how
  // this is going. Reconnecting will try again." Grok Bot shows one.
  it("a chat opened again while Atlas is out of reach says one line: that it may be out of date", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    engine.seed("globex", [["rep", "And Globex?"]], "Globex");
    await openSessionPage(engine);
    await openFromRail("Acme");
    await waitFor(() => expect(said()).toEqual(["youHow is Acme doing?"]));
    await openFromRail("Globex");
    await waitFor(() => expect(said()).toEqual(["youAnd Globex?"]));

    signIn.verdict = "unreachable";
    engine.refusing = true;
    await engineDoes(() => engine.drop());
    await openFromRail("Acme");

    const line = await screen.findByRole("status", { name: "Out of date" });
    expect(line).toHaveTextContent(
      // R192: R147's words.
      "This may be out of date.",
    );
    await waitFor(() => expect(said()).toEqual(["youHow is Acme doing?"]));
    expect(screen.queryByText(/couldn't read how this is going/)).not.toBeInTheDocument();
  });

  // The real-app run 2026-11-10-20-21-41-20: opening the chat already open kept its copy with no
  // line, where opening another said it.
  it("the chat already open, opened again while Atlas is out of reach, says it may be out of date too, and refreshes once back", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    await openSessionPage(engine);
    await openFromRail("Acme");
    await waitFor(() => expect(said()).toEqual(["youHow is Acme doing?"]));

    signIn.verdict = "unreachable";
    engine.refusing = true;
    await engineDoes(() => engine.drop());
    await openFromRail("Acme");

    const line = await screen.findByRole("status", { name: "Out of date" });
    expect(line).toHaveTextContent(
      // R192: R147's words.
      "This may be out of date.",
    );
    expect(said()).toEqual(["youHow is Acme doing?"]);
    // Kept while the chat was out of reach, with no event to replay: only reading it again shows it.
    engine.stored.store("acme", "atlas", "Acme is up 4% this week.");

    signIn.verdict = "signed-in";
    engine.refusing = false;
    await waitFor(() =>
      expect(screen.queryByRole("status", { name: "Out of date" })).not.toBeInTheDocument(),
    );
    await waitFor(() =>
      expect(said()).toEqual(["youHow is Acme doing?", "atlasAcme is up 4% this week."]),
    );
  });

  it("the chat already open, gone back to from Home while Atlas is out of reach, says it may be out of date", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    await openSessionPage(engine);
    await openFromRail("Acme");
    await waitFor(() => expect(said()).toEqual(["youHow is Acme doing?"]));

    signIn.verdict = "unreachable";
    engine.refusing = true;
    await engineDoes(() => engine.drop());
    await openFromRail("Home");
    await openFromRail("Acme");

    expect(await screen.findByRole("status", { name: "Out of date" })).toBeInTheDocument();
    expect(said()).toEqual(["youHow is Acme doing?"]);
  });

  it("a chat whose job Atlas couldn't read while connected still says so, the only line that does", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    engine.handlers["task.list"] = (_params, { refuse }) =>
      refuse({ code: -32603, message: "Temporary read failure." });
    await openSessionPage(engine);
    await openFromRail("Acme");

    expect(
      await screen.findByText(
        "Atlas couldn't read how this is going. Reconnecting will try again.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole("status", { name: "Out of date" })).not.toBeInTheDocument();
  });

  it("after the engine restarts, the open session reloads what was stored and the next message continues it", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Hi{Enter}");
    const first = await engine.nextRun();
    await engineDoes(() => first.complete("Hello."));

    await engineDoes(() => engine.restart());
    await reconnected(engine);
    await waitFor(() =>
      expect(sessionCalls(engine)).toEqual([
        "session.create",
        "prompt.submit",
        "session.events.since",
        "session.resume",
        "session.history",
      ]),
    );
    await user.type(messageBox(), "Are you back?{Enter}");
    const next = await engine.nextRun();

    expect(next.sessionId).toBe(first.sessionId);
    expect(within(sessionLog()).getAllByText(/Hi|Hello\.|Are you back\?/)).toHaveLength(3);
  });

  it("a reply the engine was writing when it restarted gives way to what was stored", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Hi{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.delta("Hel"));

    await engineDoes(() => engine.restart());
    await reconnected(engine);

    await waitFor(() => expect(said()).toEqual(["youHi"]));
    await user.type(messageBox(), "Hi again");
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  });

  it("opening a session mid-reply shows the reply so far, then each later part once", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]]);
    const run = engine.runElsewhere("acme", "Did the renewal move?");
    run.delta("It moved ");
    const { user } = await openSessionPage(engine);

    await user.click(await screen.findByRole("button", { name: "How is Acme doing?" }));
    await waitFor(() =>
      expect(said()).toEqual([
        "youHow is Acme doing?",
        "youDid the renewal move?",
        "atlasIt moved",
      ]),
    );
    await engineDoes(() => run.delta("to April."));
    await engineDoes(() => run.complete());

    expect(said().at(-1)).toBe("atlasIt moved to April.");
  });

  it("a continued reply shared by history and inflight shows each message once", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "Find Acme buyers"]], "Acme campaign");
    const run = engine.runElsewhere("acme", "Continue the paid campaign");
    run.send("Finding the buyers now.", { callId: "people" });
    const readHistory = engine.handlers["session.history"];
    engine.handlers["session.history"] = (params, exchange) =>
      readHistory(params, {
        ...exchange,
        answer: (history) =>
          exchange.answer({
            ...history,
            messages: [
              ...history.messages,
              {
                id: 999,
                role: "atlas",
                text: "",
                created_at: 1,
                interrupted: false,
                compacted: false,
                parts: [
                  { kind: "text", text: "Your quote is ready." },
                  ...structuredClone(run.parts),
                ],
              },
            ],
          }),
      });
    await openSessionPage(engine);
    await openFromRail("Acme campaign");

    await waitFor(() =>
      expect(within(sessionLog()).getAllByText("Finding the buyers now.")).toHaveLength(1),
    );
    expect(within(sessionLog()).getAllByText("Your quote is ready.")).toHaveLength(1);
    await engineDoes(() => run.send("Found 4 buyers. The campaign is ready.", { callId: "done" }));
    await engineDoes(() => run.complete());

    expect(within(sessionLog()).getAllByText("Finding the buyers now.")).toHaveLength(1);
    expect(within(sessionLog()).getByText("Found 4 buyers. The campaign is ready.")).toBeVisible();
  });

  it("the same call ID in a previous turn stays separate from the current run", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "acme",
      [
        ["rep", "Find earlier buyers"],
        ["atlas", "", [sent("people", "Found the earlier buyers.")]],
      ],
      "Acme campaign",
    );
    const run = engine.runElsewhere("acme", "Find more buyers");
    run.send("Finding new buyers.", { callId: "people" });
    await openSessionPage(engine);
    await openFromRail("Acme campaign");

    await waitFor(() =>
      expect(within(sessionLog()).getByText("Finding new buyers.")).toBeInTheDocument(),
    );
    await engineDoes(() => run.send("Found new buyers.", { callId: "found" }));
    await engineDoes(() => run.complete());

    expect(within(sessionLog()).getByText("Found the earlier buyers.")).toBeInTheDocument();
    expect(within(sessionLog()).getByText("Found new buyers.")).toBeInTheDocument();
    expect(sessionLog().querySelectorAll('[data-role="atlas"]')).toHaveLength(2);
  });

  it("a job's next run that has stored nothing yet carries on Atlas's last reply", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "ipl",
      [
        ["rep", "Build me an IPL dashboard"],
        ["atlas", "", [sent("read-1", "Found 15 matches in the 2021 season.")]],
      ],
      "Dashboard creation",
    );
    const run = engine.continueElsewhere("ipl");
    run.send("Reading the 2022 season next.", { callId: "read-2" });
    await openSessionPage(engine);
    await openFromRail("Dashboard creation");

    await waitFor(() =>
      expect(within(sessionLog()).getByText("Reading the 2022 season next.")).toBeInTheDocument(),
    );
    expect(sessionLog().querySelectorAll('[data-role="atlas"]')).toHaveLength(1);

    await engineDoes(() => run.send("Here is your dashboard.", { callId: "ready" }));
    await engineDoes(() => run.complete());
    expect(within(sessionLog()).getAllByText("Found 15 matches in the 2021 season.")).toHaveLength(
      1,
    );
    expect(sessionLog().querySelectorAll('[data-role="atlas"]')).toHaveLength(1);
  });

  it("a run the user's new message started is a reply of its own, even with no shared message", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "ipl",
      [
        ["rep", "Build me an IPL dashboard"],
        ["atlas", "Here is your dashboard."],
      ],
      "Dashboard creation",
    );
    const run = engine.runElsewhere("ipl", "Add the 2016 season");
    run.send("Reading the 2016 season.", { callId: "read-3" });
    await openSessionPage(engine);
    await openFromRail("Dashboard creation");

    await waitFor(() =>
      expect(within(sessionLog()).getByText("Reading the 2016 season.")).toBeInTheDocument(),
    );
    expect(sessionLog().querySelectorAll('[data-role="atlas"]')).toHaveLength(2);
  });

  it("a message both the stored reply and the run going hold shows once", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "ipl",
      [
        ["rep", "Build me an IPL dashboard"],
        ["atlas", "", [sent("first", "Reading the seasons first.")]],
      ],
      "Dashboard creation",
    );
    const run = engine.continueElsewhere("ipl");
    run.send("Reading the seasons first.", { callId: "first" });
    run.send("Reading the 2017 season.", { callId: "read-4" });
    await openSessionPage(engine);
    await openFromRail("Dashboard creation");

    await waitFor(() =>
      expect(within(sessionLog()).getByText("Reading the 2017 season.")).toBeInTheDocument(),
    );
    expect(within(sessionLog()).getAllByText("Reading the seasons first.")).toHaveLength(1);
    expect(sessionLog().querySelectorAll('[data-role="atlas"]')).toHaveLength(1);
  });

  it("a run started on another computer shows live in the session open here", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [
      ["rep", "How is Acme doing?"],
      ["atlas", "Acme renews in March."],
    ]);
    const { user, messageBox } = await openSessionPage(engine);
    await user.click(await screen.findByRole("button", { name: "How is Acme doing?" }));
    await waitFor(() => expect(said()).toHaveLength(2));

    const run = engine.runElsewhere("acme", "Did the renewal move?");
    await engineDoes(() => run.delta("It moved "));
    await waitFor(() =>
      expect(said().slice(2)).toEqual(["youDid the renewal move?", "atlasIt moved"]),
    );
    await user.type(messageBox(), "And Globex?");
    // While Atlas answers, what the rep types turns stop back into Send: it would go now, as a
    // correction.
    expect(screen.getByRole("button", { name: "Send" })).toBeInTheDocument();
    await engineDoes(() => run.delta("to April."));
    await engineDoes(() => run.complete());

    expect(said().slice(2)).toEqual(["youDid the renewal move?", "atlasIt moved to April."]);
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  });
});

// R192 (merge B2): a loss is said once a page. While the top bar says Atlas can't be reached, a chat
// draws no out-of-date line of its own.
it("a chat opened while Atlas is offline says nothing of its own beside the top bar's line", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    await openSessionPage(engine);
    await openFromRail("Acme");
    await waitFor(() => expect(said()).toEqual(["youHow is Acme doing?"]));
    signIn.verdict = "unreachable";
    engine.refusing = true;
    await engineDoes(() => engine.drop());
    await openFromRail("Acme");
    await act(() => vi.advanceTimersByTimeAsync(21_000));
    expect(screen.getByRole("status", { name: "Offline" })).toHaveTextContent(
      "Atlas can't be reached. Showing what it last had.",
    );
    expect(screen.queryByRole("status", { name: "Out of date" })).not.toBeInTheDocument();
  } finally {
    signIn.verdict = "signed-in";
    vi.useRealTimers();
  }
});
