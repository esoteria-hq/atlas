// Corrections on the Session page: the rep sends while Atlas works, and the message shows inside the reply
// where the run took it in.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { RPC_ERROR_CODES } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { sessionLog, engineDoes, openSessionPage, said, sessionCalls } from "./open-session";

const button = (name: string) => screen.queryByRole("button", { name });

/** The Session page with the rep's question answered so far by "Acme renews ". */
async function midReply(engine: FakeEngine) {
  const page = await openSessionPage(engine);
  await page.user.type(page.messageBox(), "How are my deals?{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => run.delta("Acme renews "));
  return { ...page, run };
}

describe("corrections", () => {
  it("while Atlas works the rep sends a correction, which shows inside the reply where it arrived", async () => {
    const engine = new FakeEngine();
    const { user, messageBox, run } = await midReply(engine);

    await user.type(messageBox(), "Actually, Globex first{Enter}");

    await waitFor(() => expect(run.corrections).toEqual(["Actually, Globex first"]));
    expect(messageBox()).toHaveValue("");
    expect(button("Stop")).toBeInTheDocument();
    expect(said()).toEqual(["youHow are my deals?", "atlasAcme renewsActually, Globex first"]);

    await engineDoes(() => run.delta("Globex stalled in legal."));
    await engineDoes(() => run.complete());

    expect(said()).toEqual([
      "youHow are my deals?",
      "atlasAcme renewsActually, Globex firstGlobex stalled in legal.",
    ]);
    expect(sessionCalls(engine)).toEqual(["session.create", "prompt.submit", "prompt.submit"]);
    expect(button("Stop")).not.toBeInTheDocument();
  });

  it("while Atlas works a send button sits beside stop once the rep has typed", async () => {
    const engine = new FakeEngine();
    const { user, messageBox, run } = await midReply(engine);
    expect(button("Send")).not.toBeInTheDocument();

    await user.type(messageBox(), "Globex first");
    await user.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() => expect(run.corrections).toEqual(["Globex first"]));
    expect(button("Stop")).toBeInTheDocument();
  });

  it("a correction stays where it arrived when the session is opened again", async () => {
    const engine = new FakeEngine();
    const { user, messageBox, run } = await midReply(engine);
    await user.type(messageBox(), "Globex first{Enter}");
    await waitFor(() => expect(run.corrections).toHaveLength(1));
    await engineDoes(() => run.delta("Globex stalled."));
    await engineDoes(() => run.complete());
    await engineDoes(() => engine.title(run.sessionId, "How are my deals?"));

    await user.click(
      within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
        name: "Home",
      }),
    );
    // Bold in the rail, it says it waits on the user (R25).
    await user.click(await screen.findByRole("button", { name: /^How are my deals\?/ }));

    await waitFor(() =>
      expect(said()).toEqual([
        "youHow are my deals?",
        "atlasAcme renewsGlobex firstGlobex stalled.",
      ]),
    );
  });

  it("a correction sent from another computer shows in the reply too", async () => {
    const engine = new FakeEngine();
    const { run } = await midReply(engine);

    await engineDoes(() => run.correctedElsewhere("Globex first"));

    expect(said()).toEqual(["youHow are my deals?", "atlasAcme renewsGlobex first"]);
  });

  it("a correction Atlas couldn't take says why", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await midReply(engine);
    engine.correctionRefusal = "You stopped Atlas before it read this message.";

    await user.type(messageBox(), "Globex first{Enter}");

    expect(
      await within(sessionLog()).findByText(
        "Atlas couldn't take this message. You stopped Atlas before it read this message.",
      ),
    ).toBeInTheDocument();
  });
});

it("shows a correction waiting for acceptance until the engine stores it", async () => {
  const engine = new FakeEngine();
  const { user, messageBox } = await midReply(engine);
  const submit = engine.handlers["prompt.submit"];
  let accept: (() => void) | undefined;
  engine.handlers["prompt.submit"] = (params, exchange) => {
    accept = () => submit(params, exchange);
  };
  await user.type(messageBox(), "Omit Globex{Enter}");
  expect(
    await within(sessionLog()).findByText("Waiting for Atlas to read this message."),
  ).toBeVisible();
  await engineDoes(() => accept?.());
  await waitFor(() =>
    expect(
      within(sessionLog()).queryByText("Waiting for Atlas to read this message."),
    ).not.toBeInTheDocument(),
  );
});

it("keeps a disconnected correction uncertain and reconciles its accepted replay once", async () => {
  const engine = new FakeEngine();
  const { user, messageBox, run } = await midReply(engine);
  // The engine has the correction but its answer is lost with the connection. As the engine does
  // (atlas/api/session_corrections.py), prompt.status waits for the run to take it in, then says
  // it landed, so the test does not depend on when the window dials again.
  let taken: (messageId: number) => void = () => undefined;
  const landed = new Promise<number>((resolve) => (taken = resolve));
  engine.handlers["prompt.submit"] = () => undefined;
  engine.handlers["prompt.status"] = (_params, { answer }) =>
    void landed.then((message_id) => answer({ received: true, message_id }));
  await user.type(messageBox(), "Omit Globex{Enter}");
  await engineDoes(() => engine.sockets.at(-1)?.lose());
  expect(
    await within(sessionLog()).findByText(/Waiting to confirm whether Atlas received this message/),
  ).toBeVisible();
  expect(
    within(sessionLog()).queryByText(/Atlas couldn't take this message/),
  ).not.toBeInTheDocument();
  await engineDoes(() => run.corrected("Omit Globex", taken));
  await waitFor(() =>
    expect(
      within(sessionLog()).queryByText(/Waiting to confirm whether Atlas received this message/),
    ).not.toBeInTheDocument(),
  );
  expect(within(sessionLog()).getAllByText("Omit Globex")).toHaveLength(1);
  expect(within(sessionLog()).queryByText(/didn't reach Atlas/)).not.toBeInTheDocument();
  expect(run.corrections).toEqual(["Omit Globex"]);
});

it("keeps an accepted correction accepted if its RPC acknowledgement connection then drops", async () => {
  const engine = new FakeEngine();
  const { user, messageBox, run } = await midReply(engine);
  engine.handlers["prompt.submit"] = () => undefined;
  await user.type(messageBox(), "Omit Globex{Enter}");
  await engineDoes(() => run.correctedElsewhere("Omit Globex"));
  await engineDoes(() => engine.sockets.at(-1)?.lose());
  expect(
    within(sessionLog()).queryByText(/Waiting to confirm whether Atlas received this message/),
  ).not.toBeInTheDocument();
  expect(
    within(sessionLog()).queryByText(/Atlas couldn't take this message/),
  ).not.toBeInTheDocument();
  expect(within(sessionLog()).getAllByText("Omit Globex")).toHaveLength(1);
});

/** Holds every correction unread until the returned call refuses them, as the engine does when
 * the run stops or ends before reading them. */
function holdCorrections(engine: FakeEngine) {
  const held: (() => void)[] = [];
  engine.handlers["prompt.submit"] = (_params, { refuse }) => {
    held.push(() =>
      refuse({
        code: RPC_ERROR_CODES.SESSION_BUSY,
        message: "You stopped Atlas before it read this message.",
      }),
    );
  };
  return () => held.splice(0).forEach((refuse) => refuse());
}

it("a correction Stop left unread stays with why, its words back in the empty message box", async () => {
  const engine = new FakeEngine();
  const { user, messageBox } = await midReply(engine);
  const refuseHeld = holdCorrections(engine);
  await user.type(messageBox(), "Omit Globex{Enter}");
  expect(
    await within(sessionLog()).findByText("Waiting for Atlas to read this message."),
  ).toBeVisible();

  await user.click(screen.getByRole("button", { name: "Stop" }));
  await engineDoes(() => refuseHeld());

  expect(
    await within(sessionLog()).findByText(/You stopped Atlas before it read this message/),
  ).toBeVisible();
  expect(within(sessionLog()).getByText("Omit Globex")).toBeVisible();
  expect(messageBox()).toHaveValue("Omit Globex");
});

it("a correction still unread stays waiting when the user leaves the chat and comes back", async () => {
  const engine = new FakeEngine();
  const { user, messageBox, run } = await midReply(engine);
  holdCorrections(engine);
  await user.type(messageBox(), "Omit Globex{Enter}");
  await within(sessionLog()).findByText("Waiting for Atlas to read this message.");
  await engineDoes(() => engine.title(run.sessionId, "How are my deals?"));

  await user.click(
    within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
      name: "Home",
    }),
  );
  // Bold in the rail, it says it waits on the user (R25).
  await user.click(await screen.findByRole("button", { name: /^How are my deals\?/ }));
  // Once the chat has caught up with the run going, after the engine's snapshot of it.
  await engineDoes(() => run.delta("Globex stalled."));
  await within(sessionLog()).findByText(/Globex stalled\./);

  expect(within(sessionLog()).getByText("Omit Globex")).toBeVisible();
  expect(within(sessionLog()).getByText("Waiting for Atlas to read this message.")).toBeVisible();
});

it("a correction refused while the user was in another chat stays with why when they come back", async () => {
  const engine = new FakeEngine();
  const { user, messageBox, run } = await midReply(engine);
  const refuseHeld = holdCorrections(engine);
  await user.type(messageBox(), "Omit Globex{Enter}");
  await within(sessionLog()).findByText("Waiting for Atlas to read this message.");
  await engineDoes(() => engine.title(run.sessionId, "How are my deals?"));
  const atlasNav = () => within(screen.getByRole("navigation", { name: "Atlas" }));

  await user.click(atlasNav().getByRole("button", { name: "Home" }));
  await engineDoes(() => refuseHeld());
  await engineDoes(() => run.stop());
  // Bold in the rail, it says it waits on the user (R25).
  await user.click(await screen.findByRole("button", { name: /^How are my deals\?/ }));

  expect(await within(sessionLog()).findByText("Omit Globex")).toBeVisible();
  expect(
    within(sessionLog()).getByText(/You stopped Atlas before it read this message/),
  ).toBeVisible();
});

it("a correction refused before the run ends stays with why, leaving what the user typed since", async () => {
  const engine = new FakeEngine();
  const { user, messageBox, run } = await midReply(engine);
  const refuseHeld = holdCorrections(engine);
  await user.type(messageBox(), "Omit Globex{Enter}");
  await within(sessionLog()).findByText("Waiting for Atlas to read this message.");
  await user.type(messageBox(), "and Initech");

  await engineDoes(() => refuseHeld());
  await engineDoes(() => run.stop());

  expect(
    await within(sessionLog()).findByText(/You stopped Atlas before it read this message/),
  ).toBeVisible();
  expect(within(sessionLog()).getByText("Omit Globex")).toBeVisible();
  expect(messageBox()).toHaveValue("and Initech");
});
