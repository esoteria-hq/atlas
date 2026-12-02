// Stopping a reply on the Session page: the send button turns into stop, and a stopped reply says so.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { RPC_ERROR_CODES } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { sessionLog, engineDoes, openSessionPage, said, sessionCalls } from "./open-session";

const button = (name: string) => screen.queryByRole("button", { name });
const stoppedMarks = () => within(sessionLog()).queryAllByText(/^Stopped/);

describe("stop", () => {
  it("while Atlas works the send button is stop, and stopping keeps what Atlas wrote, marked stopped", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    expect(button("Stop")).not.toBeInTheDocument();

    await user.type(messageBox(), "When does Acme renew?{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.delta("Acme renews "));
    expect(button("Send")).not.toBeInTheDocument();
    expect(stoppedMarks()).toHaveLength(0);

    await user.click(screen.getByRole("button", { name: "Stop" }));

    await waitFor(() => expect(button("Send")).toBeInTheDocument());
    expect(button("Stop")).not.toBeInTheDocument();
    expect(sessionCalls(engine)).toEqual(["session.create", "prompt.submit", "session.interrupt"]);
    expect(said()).toEqual(["youWhen does Acme renew?", "atlasAcme renewsStopped."]);
    expect(stoppedMarks()).toHaveLength(1);
  });

  it("the next message after a stop is answered as usual", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "When does Acme renew?{Enter}");
    const stopped = await engine.nextRun();
    await engineDoes(() => stopped.delta("Acme renews "));
    await user.click(screen.getByRole("button", { name: "Stop" }));
    await waitFor(() => expect(button("Send")).toBeInTheDocument());

    await user.type(messageBox(), "Just the date{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.delta("March 3."));
    await engineDoes(() => run.complete());

    expect(said()).toEqual([
      "youWhen does Acme renew?",
      "atlasAcme renewsStopped.",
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
    await waitFor(() => expect(button("Send")).toBeInTheDocument());
    await engineDoes(() => engine.title(run.sessionId, "When does Acme renew?"));

    await user.click(
      within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
        name: "Home",
      }),
    );
    await user.click(await screen.findByRole("button", { name: "When does Acme renew?" }));

    await waitFor(() =>
      expect(said()).toEqual(["youWhen does Acme renew?", "atlasAcme renewsStopped."]),
    );
  });

  it("a stop keeps the messages Atlas sent, never the steps it kept from running", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Remember my region{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.send("Saving that."));

    // The stop cut the model call short after it had asked for a step, which never ran.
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
    expect(said()).toEqual(["youRemember my region", "atlasSaving that.Stopped."]);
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
    // The message box spans the window's foot under the toast.
    const toastFoot = await refusedStopToastFoot({ x: 370, y: boxTop, width: 760, height: 48 });
    expect(toastFoot).toBeLessThanOrEqual(boxTop);
  });

  it("a toast beside the message box, over the side pane, stays at the window's foot", async () => {
    const boxTop = window.innerHeight - 64;
    // The side pane is open: the message box ends left of the toast, which sits over the pane.
    const toastFoot = await refusedStopToastFoot({ x: 16, y: boxTop, width: 560, height: 48 });
    expect(toastFoot).toBeGreaterThan(boxTop + 48);
  });
});

/** Where the toast a refused Stop shows ends, with the message box drawn at `drawn`: jsdom lays
 * nothing out, so the box is placed where the window would draw it. */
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
  // The host is fixed to the window, so its foot is `bottom` above the window's.
  return window.innerHeight - parseFloat(getComputedStyle(host).bottom);
}
