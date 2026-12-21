// Stopping a reply on the Session page: the send button turns into stop, and a stopped reply says so.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { RPC_ERROR_CODES } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import {
  sessionLog,
  engineDoes,
  openSessionPage,
  openTeammateSession,
  said,
  sessionCalls,
} from "./open-session";

const button = (name: string) => screen.queryByRole("button", { name });
const stoppedMarks = () => within(sessionLog()).queryAllByText(/^You stopped this/);

describe("stop", () => {
  it("while Atlas works the send button is a solid stop key, and stopping keeps what Atlas wrote", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    expect(button("Stop")).not.toBeInTheDocument();

    await user.type(messageBox(), "When does Acme renew?{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.delta("Acme renews "));
    expect(button("Send")).not.toBeInTheDocument();
    expect(button("Stop")).toHaveAttribute("data-variant", "primary");
    expect(stoppedMarks()).toHaveLength(0);

    await user.click(screen.getByRole("button", { name: "Stop" }));

    await waitFor(() => expect(button("Talk live")).toBeInTheDocument());
    expect(button("Stop")).not.toBeInTheDocument();
    expect(sessionCalls(engine)).toEqual(["session.create", "prompt.submit", "session.interrupt"]);
    expect(said()).toEqual([
      "youWhen does Acme renew?",
      "atlasAcme renewsYou stopped this response.",
    ]);
    expect(stoppedMarks()).toHaveLength(1);
  });

  it("keeps Stop beside Send while typing mid-run and shows Stopping… while stopping", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "When does Acme renew?{Enter}");
    await engine.nextRun();

    let answerStop = () => {};
    const interrupt = engine.handlers["session.interrupt"];
    engine.handlers["session.interrupt"] = (params, exchange) => {
      answerStop = () => interrupt(params, exchange);
    };

    await user.type(messageBox(), "Actually check Globex");
    expect(button("Send")).toHaveAttribute("data-variant", "primary");
    expect(button("Stop")).toHaveAttribute("data-variant", "quiet");

    await user.click(screen.getByRole("button", { name: "Stop" }));
    expect(await within(sessionLog()).findByRole("status", { name: "Stopping" })).toHaveTextContent(
      "Stopping…",
    );
    expect(messageBox()).toHaveValue("Actually check Globex");

    await engineDoes(() => answerStop());
    expect(
      await within(sessionLog()).findByText("You stopped this before Atlas answered."),
    ).toBeVisible();
    expect(within(sessionLog()).queryByRole("button", { name: "Good answer" })).toBeNull();
    expect(within(sessionLog()).getByRole("button", { name: "Ask it again" })).toBeInTheDocument();
  });

  it("the next message after a stop is answered as usual", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "When does Acme renew?{Enter}");
    const stopped = await engine.nextRun();
    await engineDoes(() => stopped.delta("Acme renews "));
    await user.click(screen.getByRole("button", { name: "Stop" }));
    await waitFor(() => expect(button("Talk live")).toBeInTheDocument());

    await user.type(messageBox(), "Just the date{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.delta("March 3."));
    await engineDoes(() => run.complete());

    expect(said()).toEqual([
      "youWhen does Acme renew?",
      "atlasAcme renewsYou stopped this response.",
      "youJust the date",
      "atlasMarch 3.",
    ]);
  });

  it("a stopped reply still shows it was stopped when the session is opened again", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "When does Acme renew?{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.delta("Acme renews "));
    await user.click(screen.getByRole("button", { name: "Stop" }));
    await waitFor(() => expect(button("Talk live")).toBeInTheDocument());
    await engineDoes(() => engine.title(run.sessionId, "When does Acme renew?"));

    await user.click(
      within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
        name: "Home",
      }),
    );
    await user.click(await screen.findByRole("button", { name: "When does Acme renew?" }));

    await waitFor(() =>
      expect(said()).toEqual([
        "youWhen does Acme renew?",
        "atlasAcme renewsYou stopped this response.",
      ]),
    );
  });

  it("a stop keeps the messages Atlas sent, never the steps it kept from running", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openTeammateSession(engine);
    await user.type(messageBox(), "Remember my region{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.send("Saving that."));

    await engineDoes(() => {
      run.toolStart(
        "call-1",
        "memory",
        { action: "add", target: "user", content: "Nordics." },
        { doing: "Remembering “Nordics.” about you", did: "Remembered “Nordics.” about you" },
      );
      run.toolComplete("call-1", "memory", false, "Not run: you stopped Atlas.");
      run.stop("Saving that.");
    });

    expect(within(sessionLog()).queryByRole("group", { name: "Atlas's steps" })).toBeNull();
    expect(said()).toEqual([
      "youRemember my region",
      "atlasSaving that.You stopped this response.",
    ]);
  });

  it("a stop the engine refuses gives the Stop key back while Atlas keeps working", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "When does Acme renew?{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.delta("Acme renews "));
    engine.handlers["session.interrupt"] = (_params, { refuse }) =>
      refuse({ code: RPC_ERROR_CODES.INTERNAL_ERROR, message: "The engine couldn't stop it." });

    await user.click(screen.getByRole("button", { name: "Stop" }));

    await waitFor(() => expect(button("Stop")).toBeEnabled());
    expect(button("Stopping")).not.toBeInTheDocument();
    await engineDoes(() => run.delta("in March."));
    expect(said()).toEqual(["youWhen does Acme renew?", "atlasAcme renews in March."]);
  });

  it("a refused stop's toast sits above the message box, clear of the Stop key", async () => {
    const boxTop = window.innerHeight - 64;
    const toastFoot = await refusedStopToastFoot({ x: 370, y: boxTop, width: 760, height: 48 });
    expect(toastFoot).toBeLessThanOrEqual(boxTop);
  });

  it("a toast beside the message box, over the side pane, stays at the window's foot", async () => {
    const boxTop = window.innerHeight - 64;
    const toastFoot = await refusedStopToastFoot({ x: 16, y: boxTop, width: 560, height: 48 });
    expect(toastFoot).toBeGreaterThan(boxTop + 48);
  });
});

/** jsdom lays nothing out, so the message box is placed where the window would draw it. */
async function refusedStopToastFoot(drawn: {
  x: number;
  y: number;
  width: number;
  height: number;
}) {
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);
  await user.type(messageBox(), "When does Acme renew?{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => run.delta("Acme renews "));
  engine.handlers["session.interrupt"] = (_params, { refuse }) =>
    refuse({ code: RPC_ERROR_CODES.INTERNAL_ERROR, message: "The engine couldn't stop it." });
  const box = messageBox().closest("form");
  if (!box) throw new Error("The message box is in no form.");
  vi.spyOn(box, "getBoundingClientRect").mockReturnValue(DOMRect.fromRect(drawn));

  await user.click(screen.getByRole("button", { name: "Stop" }));

  const told = await screen.findByText("Atlas couldn't stop this work. Try again.");
  const host = told.closest("[aria-live]");
  if (!(host instanceof HTMLElement)) throw new Error("The toast is outside the toast host.");
  return window.innerHeight - parseFloat(getComputedStyle(host).bottom);
}
