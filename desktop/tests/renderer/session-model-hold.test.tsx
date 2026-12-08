import { waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { sayTurn } from "./fake-turn-states";
import { engineDoes, openSessionPage, sessionCalls, sessionLog } from "./open-session";

const atlasMessages = (): HTMLElement[] =>
  Array.from(sessionLog().querySelectorAll<HTMLElement>('[data-message="atlas"]'));

describe("the Session page's model hold", () => {
  it("a reply held while the model is off says Atlas will answer it later, not that it failed", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Draft the Acme follow-up{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() =>
      run.fail("Atlas's AI service is out of credit. That's on our side, not something you did.", {
        held: true,
      }),
    );

    expect(within(sessionLog()).getByRole("alert")).toHaveTextContent(
      /^Atlas will answer this once its model is back\.$/,
    );
  });

  it("a model hold keeps its notice and retry key until an automatic run answers", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Confirm the paper beacon.{Enter}");
    const run = await engine.nextRun();
    const log = () => within(sessionLog());
    const hold = "Atlas will answer this once its model is back.";
    const outOfCredit = "Atlas's AI service is out of credit.";

    await engineDoes(() => run.fail(outOfCredit, { held: true, reason: "model_off" }));
    expect(log().getByText(hold)).toBeInTheDocument();
    expect(log().getByRole("button", { name: "Ask it again" })).toBeEnabled();

    await engineDoes(() =>
      engine
        .continueElsewhere(run.sessionId)
        .fail(outOfCredit, { held: true, reason: "model_off" }),
    );
    expect(log().getByText(hold)).toBeInTheDocument();
    expect(log().getByRole("button", { name: "Ask it again" })).toBeEnabled();

    await engineDoes(() => {
      const retry = engine.continueElsewhere(run.sessionId);
      retry.send("The paper beacon is ready.");
      retry.complete();
    });
    expect(await log().findByText("The paper beacon is ready.")).toBeInTheDocument();
    expect(log().queryByText(hold)).not.toBeInTheDocument();
    expect(atlasMessages()).toHaveLength(1);
    expect(sessionCalls(engine).filter((method) => method === "prompt.submit")).toHaveLength(1);
  });

  it("only an accepted idle Dismiss clears the hold and leaves already sent words", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    const prompt = "Confirm the paper beacon.";
    const notice = "Atlas will answer this once its model is back.";
    await user.type(messageBox(), `${prompt}{Enter}`);
    const run = await engine.nextRun();
    const taskId = `turn-of-${run.sessionId}`;
    const stop = engine.handlers["task.stop"];
    let accept = false;
    engine.handlers["task.stop"] = (params, exchange) => {
      if (!accept) return exchange.answer({ accepted: false });
      stop(params, exchange);
      sayTurn(engine, run.sessionId, { state: "idle", ended: "stopped" });
    };
    await engineDoes(() => {
      engine.tasks.set(taskId, {
        id: taskId,
        session_id: run.sessionId,
        instruction: prompt,
        parent_id: null,
        status: "waiting",
        wait_reason: "model",
        result: "",
        stop_requested: false,
        iterations: 0,
        spent_usd: 0,
        created_at: 1,
        updated_at: 2,
      });
      sayTurn(engine, run.sessionId, { state: "held" });
      run.send("I found the paper beacon.");
      run.fail("Out of credit.", { held: true, reason: "model_off" });
    });
    const log = within(sessionLog());
    await user.click(await log.findByRole("button", { name: "Dismiss" }));
    await log.findByText("It changed in the meantime. Try again.");
    expect(log.getByText(notice)).toBeInTheDocument();
    expect(log.getByRole("button", { name: "Ask it again" })).toBeEnabled();

    accept = true;
    await user.click(log.getByRole("button", { name: "Dismiss" }));
    await log.findByText("Stopped");
    expect(log.queryByText(notice)).not.toBeInTheDocument();
    expect(log.queryByRole("button", { name: "Ask it again" })).not.toBeInTheDocument();
    expect(log.getByText("I found the paper beacon.")).toBeInTheDocument();
  });

  it("an answer to a typed follow-up clears the earlier hold on the same task", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    const notice = "Atlas will answer this once its model is back.";
    await user.type(messageBox(), "Confirm the paper beacon.{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      sayTurn(engine, run.sessionId, { state: "held" });
      run.fail("Out of credit.", { held: true, reason: "model_off" });
    });
    const log = within(sessionLog());
    expect(log.getByText(notice)).toBeInTheDocument();

    await user.type(messageBox(), "Use the blue beacon instead.{Enter}");
    const retry = await engine.nextRun();
    expect(retry.sessionId).toBe(run.sessionId);
    await engineDoes(() => sayTurn(engine, run.sessionId, { state: "working" }));
    expect(log.getByText(notice)).toBeInTheDocument();
    await engineDoes(() => {
      retry.send("The blue beacon is ready.");
      retry.complete();
      sayTurn(engine, run.sessionId, { state: "idle", ended: "answered" });
    });
    expect(log.getByText("The blue beacon is ready.")).toBeInTheDocument();
    expect(log.queryByText(notice)).not.toBeInTheDocument();
    expect(log.getAllByRole("button", { name: "Ask it again" })).toHaveLength(1);
  });

  it("a different turn does not inherit the prior task's hold", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    const notice = "Atlas will answer this once its model is back.";
    await user.type(messageBox(), "Confirm the paper beacon.{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      sayTurn(engine, run.sessionId, { state: "held" });
      run.fail("Out of credit.", { held: true, reason: "model_off" });
    });
    const log = within(sessionLog());
    expect(log.getByText(notice)).toBeInTheDocument();

    await user.type(messageBox(), "Confirm the paper beacon.{Enter}");
    await engine.nextRun();
    await engineDoes(() => sayTurn(engine, run.sessionId, { state: "working" }, 90, "next-turn"));
    expect(log.getAllByText("Confirm the paper beacon.")).toHaveLength(2);
    expect(log.queryByText(notice)).not.toBeInTheDocument();
  });

  it("a second 402 keeps the hold beside a delivered message now in history", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    const notice = "Atlas will answer this once its model is back.";
    const words = "I found the paper beacon.";
    await user.type(messageBox(), "Confirm the paper beacon.{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      sayTurn(engine, run.sessionId, { state: "held" });
      run.send(words);
      engine.seed(run.sessionId, [["atlas", words, structuredClone(run.parts)]]);
      run.fail("Out of credit.", { held: true, reason: "model_off" });
    });
    const log = within(sessionLog());
    expect(log.getByText(notice)).toBeInTheDocument();
    expect(log.getAllByText(words)).toHaveLength(1);
    await engineDoes(() =>
      engine.continueElsewhere(run.sessionId).fail("Out of credit.", {
        held: true,
        reason: "model_off",
      }),
    );
    await waitFor(() => expect(sessionCalls(engine)).toContain("session.history"));
    expect(log.getAllByText(words)).toHaveLength(1);
    expect(log.getByText(notice)).toBeInTheDocument();
    expect(log.getByRole("button", { name: "Ask it again" })).toBeEnabled();
    expect(engine.repMessageIds(run.sessionId)).toHaveLength(1);

    await engineDoes(() => sayTurn(engine, run.sessionId, { state: "idle", ended: "stopped" }));
    expect(log.getAllByText(words)).toHaveLength(1);
    expect(log.queryByText(notice)).not.toBeInTheDocument();
    expect(log.queryByRole("button", { name: "Ask it again" })).not.toBeInTheDocument();
  });

  it.each([false, true])(
    "a fresh 402 arriving during a history read survives its commit (previous hold stopped: %s)",
    async (stopped) => {
      const engine = new FakeEngine();
      const { user, messageBox } = await openSessionPage(engine);
      const notice = "Atlas will answer this once its model is back.";
      await user.type(messageBox(), "Confirm the paper beacon.{Enter}");
      const run = await engine.nextRun();
      await engineDoes(() => {
        sayTurn(engine, run.sessionId, { state: "held" });
        run.fail("Out of credit.", { held: true, reason: "model_off" });
      });
      const log = within(sessionLog());
      expect(log.getByText(notice)).toBeInTheDocument();

      const read = engine.handlers["session.history"];
      const pending: (() => void)[] = [];
      engine.handlers["session.history"] = (params, exchange) =>
        pending.push(() => read(params, exchange));
      const retry = engine.continueElsewhere(run.sessionId);
      await engineDoes(() => {
        if (stopped) retry.fail("Still out of credit.", { held: true, reason: "model_off" });
        else retry.status("Checking the beacon");
      });
      await waitFor(() => expect(pending).toHaveLength(1));
      await engineDoes(() => {
        if (stopped) sayTurn(engine, run.sessionId, { state: "idle", ended: "stopped" });
        sayTurn(engine, run.sessionId, { state: "working" });
      });
      if (stopped) expect(log.queryByText(notice)).not.toBeInTheDocument();
      await engineDoes(() => {
        const next = stopped ? engine.continueElsewhere(run.sessionId) : retry;
        next.fail("Out of credit again.", { held: true, reason: "model_off" });
        sayTurn(engine, run.sessionId, { state: "held" });
      });
      engine.handlers["session.history"] = read;
      await engineDoes(() => pending.forEach((reply) => reply()));
      expect(log.getByText(notice)).toBeInTheDocument();
      expect(log.getByRole("button", { name: "Ask it again" })).toBeEnabled();
      expect(engine.repMessageIds(run.sessionId)).toHaveLength(1);
    },
  );

  it("does not restore a stopped hold from a pending read when the same task continues", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    const notice = "Atlas will answer this once its model is back.";
    await user.type(messageBox(), "Confirm the paper beacon.{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      sayTurn(engine, run.sessionId, { state: "held" });
      run.fail("Out of credit.", { held: true, reason: "model_off" });
    });
    const read = engine.handlers["session.history"];
    const pending: (() => void)[] = [];
    engine.handlers["session.history"] = (params, exchange) =>
      pending.push(() => read(params, exchange));
    await engineDoes(() =>
      engine.continueElsewhere(run.sessionId).fail("Out of credit.", {
        held: true,
        reason: "model_off",
      }),
    );
    await waitFor(() => expect(pending).toHaveLength(1));
    await engineDoes(() => sayTurn(engine, run.sessionId, { state: "idle", ended: "stopped" }));
    const log = within(sessionLog());
    expect(log.queryByText(notice)).not.toBeInTheDocument();
    await engineDoes(() => sayTurn(engine, run.sessionId, { state: "working" }));
    engine.handlers["session.history"] = read;
    await engineDoes(() => pending.forEach((reply) => reply()));
    expect(log.queryByText(notice)).not.toBeInTheDocument();
  });

  it("does not reuse an old model hold if reconnect cannot replay the newer ending", async () => {
    const engine = new FakeEngine({ replayEvents: 1 });
    const { user, messageBox } = await openSessionPage(engine);
    const notice = "Atlas will answer this once its model is back.";
    await user.type(messageBox(), "Confirm the paper beacon.{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      sayTurn(engine, run.sessionId, { state: "held" });
      run.fail("Out of credit.", { held: true, reason: "model_off" });
    });
    expect(within(sessionLog()).getByText(notice)).toBeInTheDocument();

    const read = engine.handlers["session.history"];
    engine.handlers["session.history"] = () => undefined;
    await engineDoes(() =>
      engine.continueElsewhere(run.sessionId).fail("Out of credit.", {
        held: true,
        reason: "model_off",
      }),
    );
    await waitFor(() => expect(sessionCalls(engine)).toContain("session.history"));
    engine.handlers["session.history"] = read;
    const releaseConnection = engine.holdOpening();
    await engineDoes(() => engine.drop());
    engine.continueElsewhere(run.sessionId).fail("Model allowance used up.", {
      held: true,
      reason: "allowance_used",
    });
    engine.title(run.sessionId, "Paper beacon");
    await engineDoes(releaseConnection);
    await waitFor(() =>
      expect(
        sessionCalls(engine).filter((method) => method === "session.history").length,
      ).toBeGreaterThan(1),
    );
    await engineDoes(() => sayTurn(engine, run.sessionId, { state: "held" }));
    expect(within(sessionLog()).queryByText(notice)).not.toBeInTheDocument();
  });

  it.each([false, true])(
    "uses the newest ending during catch-up (model held: %s)",
    async (held) => {
      const engine = new FakeEngine();
      const { user, messageBox } = await openSessionPage(engine);
      const notice = "Atlas will answer this once its model is back.";
      await user.type(messageBox(), "Confirm the paper beacon.{Enter}");
      const run = await engine.nextRun();
      await engineDoes(() => run.fail("Out of credit.", { held: true, reason: "model_off" }));
      expect(within(sessionLog()).getByText(notice)).toBeInTheDocument();

      const releaseConnection = engine.holdOpening();
      await engineDoes(() => engine.drop());
      const heldAgain = () =>
        engine.continueElsewhere(run.sessionId).fail("Out of credit.", {
          held: true,
          reason: "model_off",
        });
      const failed = () =>
        engine.continueElsewhere(run.sessionId).fail("The model couldn't take this request.", {
          reason: "other",
        });
      if (held) {
        failed();
        heldAgain();
      } else {
        heldAgain();
        failed();
      }
      const read = engine.handlers["session.history"];
      const pending: (() => void)[] = [];
      engine.handlers["session.history"] = (params, exchange) =>
        pending.push(() => read(params, exchange));
      await engineDoes(releaseConnection);
      await waitFor(() => expect(pending).toHaveLength(1));
      engine.handlers["session.history"] = read;
      await engineDoes(() => pending.forEach((reply) => reply()));
      const log = within(sessionLog());
      if (held) {
        expect(log.getByText(notice)).toBeInTheDocument();
        expect(log.getByRole("button", { name: "Ask it again" })).toBeEnabled();
      } else {
        expect(log.queryByText(notice)).not.toBeInTheDocument();
        expect(log.queryByRole("button", { name: "Ask it again" })).not.toBeInTheDocument();
      }
    },
  );
});
