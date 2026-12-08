// The Session page (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { version } from "../../package.json";
import { BEARER_SUBPROTOCOL, CLIENT_VERSION_SUBPROTOCOL } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { FakeSocket } from "./fake-socket";
import { sayTurn } from "./fake-turn-states";
import { signIn, statuses } from "./open-main-window";
import {
  engineDoes,
  openFromRail,
  openSessionPage,
  sessionCalls,
  sessionLog,
  wait,
} from "./open-session";

const CLAUDE_SIGNED_OUT =
  "Atlas can't use your Claude subscription: Claude Code isn't signed in. Run `claude` once to sign in, or choose another in Settings › Model.";

function onClaude(engine: FakeEngine): void {
  engine.modelKey.noKeyFile();
  engine.modelKey.view = {
    ...engine.modelKey.view,
    use: "claude-subscription",
    subscription: {
      name: "claude",
      since: 1_791_550_000,
      sign_in: "program",
      in_config: false,
      note: null,
    },
  };
}

const atlasMessages = (): HTMLElement[] =>
  Array.from(sessionLog().querySelectorAll<HTMLElement>('[data-message="atlas"]'));

describe("the Session page's replies", () => {
  it("the rep sends a message and sees each message Atlas sends in a bubble of its own", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);

    await user.type(messageBox(), "How is Acme doing?{Enter}");
    const run = await engine.nextRun();
    const log = within(sessionLog());
    expect(log.getByText("How is Acme doing?")).toBeInTheDocument();
    expect(log.getByRole("status", { name: "Atlas is working" })).toBeInTheDocument();
    expect(messageBox()).toHaveValue("");

    await engineDoes(() => run.send("Checking the Acme thread now."));
    await engineDoes(() => run.send("Found the renewal terms; checking the date next."));
    await engineDoes(() => run.send("Acme renews in **March**."));
    await engineDoes(() => run.complete());

    const bubbles = atlasMessages();
    expect(bubbles.map((bubble) => bubble.textContent)).toEqual([
      "Checking the Acme thread now.",
      "Found the renewal terms; checking the date next.",
      "Acme renews in March.",
    ]);
    expect(log.getAllByText(/Acme renews in/)).toHaveLength(1);
    expect(log.queryByRole("status", { name: "Atlas is working" })).not.toBeInTheDocument();
    expect(run.prompt).toBe("How is Acme doing?");
  });

  it("no tool step, thought or step count shows in the chat while Atlas works", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Set up a Friday recap{Enter}");
    const run = await engine.nextRun();
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });

    await engineDoes(() => run.send("Setting up your Friday recap."));
    await engineDoes(() =>
      run.toolStart(
        "call-1",
        "routine_list",
        {},
        { doing: "Reading your routines", did: "Read your routines" },
      ),
    );
    await engineDoes(() => run.toolComplete("call-1", "routine_list", true, "2 routines"));
    await engineDoes(() => run.thought("Checking which day suits the recap"));
    await act(() => vi.advanceTimersByTimeAsync(125_000));

    const log = within(sessionLog());
    expect(log.queryByRole("group", { name: "Atlas's steps" })).not.toBeInTheDocument();
    for (const hidden of [
      "Reading your routines",
      "Read your routines",
      "2 routines",
      "Checking which day suits the recap",
      "Reading your ask.",
      "Working out the next step.",
      "· 2 min",
    ])
      expect(log.queryByText(hidden)).not.toBeInTheDocument();
    expect(atlasMessages().map((bubble) => bubble.textContent)).toEqual([
      "Setting up your Friday recap.",
    ]);
    expect(log.getByRole("status", { name: "Atlas is working" })).toBeInTheDocument();
    vi.useRealTimers();
  });

  it("a file Atlas sends arrives as its card on its own, outside any box of words", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Find the Acme deck on my Mac{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() =>
      run.send("", {
        type: "attachment",
        attachment: { path: "/Volumes/Work/Acme deck.pptx", alt: "Acme deck" },
      }),
    );
    await engineDoes(() => run.complete());

    const card = within(sessionLog()).getByText(/Acme deck\.pptx/);
    expect(card.closest('[data-message="atlas"]')).toBeNull();
    expect(atlasMessages()).toEqual([]);
  });

  it("a finished reply renders GitHub-flavoured markdown: lists, bold, tables, links and code", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Where are my deals?{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() =>
      run.complete(
        [
          "Two deals need you:",
          "",
          "- **Acme** renews in March",
          "- Globex is ~~stalled~~ moving",
          "",
          "| Deal | Stage |",
          "| --- | --- |",
          "| Acme | Contract |",
          "",
          "Notes in [the CRM](https://crm.example.com/acme). Run `sync` first.",
          "",
          "```",
          "atlas sync --all",
          "```",
          "",
          "<script>alert('raw html')</script>",
          "",
          "![pipeline chart](https://images.example.com/pixel.png)",
        ].join("\n"),
      ),
    );

    const reply = within(sessionLog());
    expect(reply.getAllByRole("listitem")).toHaveLength(2);
    expect(reply.getByText("Acme", { selector: "strong" })).toBeInTheDocument();
    expect(reply.getByText("stalled", { selector: "del" })).toBeInTheDocument();
    expect(reply.getByRole("table")).toHaveTextContent("AcmeContract");
    expect(reply.getByRole("link", { name: "the CRM" })).toHaveAttribute(
      "href",
      "https://crm.example.com/acme",
    );
    expect(reply.getByText("sync", { selector: "code" })).toBeInTheDocument();
    expect(reply.getByText("atlas sync --all", { selector: "pre code" })).toBeInTheDocument();
    expect(document.querySelector("script")).toBeNull();
    expect(reply.queryByText(/raw html/)).not.toBeInTheDocument();
    expect(sessionLog().querySelector("img")).toBeNull();
    expect(document.querySelector('img[src^="http"]')).toBeNull();
    expect(reply.getByRole("link", { name: "pipeline chart" })).toHaveAttribute(
      "href",
      "https://images.example.com/pixel.png",
    );
  });

  it("a streaming reply shows its bold and links formatted before it ends", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "How is Acme doing?{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() => run.delta("Acme **renews in Mar"));
    const reply = within(sessionLog());
    expect(reply.getByText("renews in Mar", { selector: "strong" })).toBeInTheDocument();
    expect(reply.queryByText(/\*\*/)).not.toBeInTheDocument();

    await engineDoes(() => run.delta("ch**. Notes in [the CRM](https://crm.exa"));
    expect(reply.getByText("renews in March", { selector: "strong" })).toBeInTheDocument();
    expect(reply.queryByText(/\[the CRM\]/)).not.toBeInTheDocument();
    expect(reply.queryByRole("link", { name: "the CRM" })).not.toBeInTheDocument();

    await engineDoes(() => run.delta("mple.com/acme)."));
    expect(reply.getByRole("link", { name: "the CRM" })).toHaveAttribute(
      "href",
      "https://crm.example.com/acme",
    );
  });

  it("a reply that ends with an error keeps what was written and says what went wrong", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Draft the Acme follow-up{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() => run.delta("Here is a draft"));
    await engineDoes(() =>
      run.fail("Atlas's model had a problem on its side. Try again in a moment."),
    );

    expect(within(sessionLog()).getByText("Here is a draft")).toBeInTheDocument();
    expect(within(sessionLog()).getByRole("alert")).toHaveTextContent(
      "Atlas couldn't finish this reply. Atlas's model had a problem on its side. Try again in a moment.",
    );
    await user.type(messageBox(), "Try again");
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  });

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

  it("a reply held on a used-up free week's allowance says a plan carries it on", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Draft the Acme follow-up{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() =>
      run.fail("Your free week's AI allowance is used up.", {
        held: true,
        reason: "allowance_used",
      }),
    );

    expect(within(sessionLog()).getByRole("alert")).toHaveTextContent(
      /^Your free week's AI allowance is used up\. Atlas will answer this once you start a plan\.$/,
    );
  });

  it("a reply held for the user's own AI key says to add it in Settings › Model", async () => {
    const engine = new FakeEngine();
    engine.modelKey.onPlan("own-key");
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Draft the Acme follow-up{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() =>
      run.fail("Atlas needs your AI key. Add one in Settings › Model.", {
        held: true,
        reason: "your_key",
      }),
    );

    expect(await within(sessionLog()).findByRole("alert")).toHaveTextContent(
      /^Atlas needs your AI key to answer this\. Add it in Settings › Model\.$/,
    );
  });

  it("with no AI chosen on a self-hosted Atlas, a held reply names the subscriptions and the key, and opens Settings › Model", async () => {
    const engine = new FakeEngine();
    engine.modelKey.noKeyFile();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "ok how do i make it use my chatgpt{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() =>
      run.fail(
        "Atlas has no AI to run on yet. Add your own AI key, or choose your Claude or ChatGPT subscription, in Settings › Model.",
        { held: true, reason: "your_key" },
      ),
    );

    const log = within(sessionLog());
    expect(await log.findByRole("alert")).toHaveTextContent(
      /^Atlas has no AI to run on yet\. Choose your Claude or ChatGPT subscription, or add your own AI key, in Settings › Model\.$/,
    );
    await user.click(log.getByRole("button", { name: "Open Settings › Model" }));
    expect(await screen.findByRole("region", { name: "Model" })).toBeInTheDocument();
  });

  it("on a self-hosted Atlas whose saved key was refused, a held reply still names the subscriptions and the key", async () => {
    const engine = new FakeEngine();
    engine.modelKey.noKeyFile();
    engine.modelKey.view = {
      ...engine.modelKey.view,
      use: "key-refused",
      provider: "openai",
      model: "gpt-6-luna",
      saved_at: 1_791_550_000,
      refused: "OpenAI refused the key.",
    };
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "use chatgpt plz{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() =>
      run.fail(
        "Atlas has no AI to run on yet. Add your own AI key, or choose your Claude or ChatGPT subscription, in Settings › Model.",
        { held: true, reason: "your_key" },
      ),
    );

    expect(await within(sessionLog()).findByRole("alert")).toHaveTextContent(
      /^Atlas has no AI to run on yet\. Choose your Claude or ChatGPT subscription, or add your own AI key, in Settings › Model\.$/,
    );
  });

  it("a held reply shows its line and its button together, not the button while Settings › Model is read", async () => {
    const engine = new FakeEngine();
    engine.modelKey.noKeyFile();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "ok how do i make it use my chatgpt{Enter}");
    const run = await engine.nextRun();
    let answerRead = () => {};
    const read = engine.handlers["model_key.get"];
    engine.handlers["model_key.get"] = (params, exchange) => {
      answerRead = () => read(params, exchange);
    };

    await engineDoes(() =>
      run.fail("Atlas has no AI to run on yet.", { held: true, reason: "your_key" }),
    );

    const log = within(sessionLog());
    expect(log.queryByRole("alert")).toBeNull();
    expect(log.queryByRole("button", { name: "Open Settings › Model" })).toBeNull();
    await engineDoes(() => answerRead());
    expect(await log.findByRole("alert")).toBeInTheDocument();
    expect(log.getByRole("button", { name: "Open Settings › Model" })).toBeInTheDocument();
  });

  it("on the Own-key plan, the held reply's button opens Settings › Model too", async () => {
    const engine = new FakeEngine();
    engine.modelKey.onPlan("own-key");
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Draft the Acme follow-up{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() =>
      run.fail("Atlas needs your AI key. Add one in Settings › Model.", {
        held: true,
        reason: "your_key",
      }),
    );

    await user.click(
      await within(sessionLog()).findByRole("button", { name: "Open Settings › Model" }),
    );
    expect(await screen.findByRole("region", { name: "Model" })).toBeInTheDocument();
  });

  it("on a Claude subscription that can't run, a failed reply names it and what fixes it, and opens Settings › Model", async () => {
    const engine = new FakeEngine();
    onClaude(engine);
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "ok how do i make it use my chatgpt{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() => run.fail(CLAUDE_SIGNED_OUT, { reason: "your_key" }));

    const log = within(sessionLog());
    expect((await log.findByRole("alert")).textContent).toBe(CLAUDE_SIGNED_OUT);
    await user.click(log.getByRole("button", { name: "Open Settings › Model" }));
    expect(await screen.findByRole("region", { name: "Model" })).toBeInTheDocument();
  });

  it("a reply held on a Claude subscription that can't run names it, not a key", async () => {
    const engine = new FakeEngine();
    onClaude(engine);
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Draft the Acme follow-up{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() => run.fail(CLAUDE_SIGNED_OUT, { held: true, reason: "your_key" }));

    expect((await within(sessionLog()).findByRole("alert")).textContent).toBe(CLAUDE_SIGNED_OUT);
  });

  it("dials the engine on the rep's server, carrying the token as the bearer subprotocol", async () => {
    const engine = new FakeEngine();
    await openSessionPage(engine, {
      serverUrl: "https://dana.atlas.example.com",
      token: "rep-token",
    });

    await waitFor(() => expect(engine.sockets).toHaveLength(1));

    expect(engine.socket.url).toBe("wss://dana.atlas.example.com/ws");
    expect(engine.socket.protocols).toEqual([
      `${BEARER_SUBPROTOCOL}rep-token`,
      `${CLIENT_VERSION_SUBPROTOCOL}${version}`,
    ]);
  });

  it("the next message continues the same session, once Atlas has finished answering", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Hi{Enter}");
    const first = await engine.nextRun();

    expect(screen.getByRole("button", { name: "Stop" })).toBeInTheDocument();
    await user.type(messageBox(), "And Globex?");
    expect(screen.getByRole("button", { name: "Send" })).toBeInTheDocument();
    await engineDoes(() => first.complete("Hello."));
    expect(messageBox()).toHaveValue("And Globex?");
    await user.click(screen.getByRole("button", { name: "Send" }));
    const second = await engine.nextRun();

    expect(sessionCalls(engine)).toEqual(["session.create", "prompt.submit", "prompt.submit"]);
    expect(second.sessionId).toBe(first.sessionId);
    expect(second.prompt).toBe("And Globex?");
    expect(within(sessionLog()).getAllByText(/Hi|Hello\.|And Globex\?/)).toHaveLength(3);
  });

  it("events from another session never land in the open one", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Hi{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() =>
      engine.socket.deliver({
        jsonrpc: "2.0",
        method: "event",
        params: {
          type: "message.delta",
          session_id: "session-elsewhere",
          seq: 1,
          payload: { text: "Not yours" },
        },
      }),
    );
    await engineDoes(() => run.delta("Hello."));

    expect(within(sessionLog()).queryByText(/Not yours/)).not.toBeInTheDocument();
    expect(within(sessionLog()).getByText("Hello.")).toBeInTheDocument();
  });

  it("with the server out of reach, nothing is sent and the rep's words stay", async () => {
    const engine = new FakeEngine();
    engine.refusing = true;
    signIn.verdict = "unreachable";
    const { user, messageBox } = await openSessionPage(engine);

    await user.type(messageBox(), "Hi{Enter}");

    expect(statuses()).toContain(
      "Atlas hasn't answered yet, so it can't answer yet. Ask again when it's back.",
    );
    expect(messageBox()).toHaveValue("Hi");
  });

  it("pings the engine every 15 s and reconnects once it has said nothing for 60 s", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "Hi"]], "Acme");
    await openSessionPage(engine);
    await openFromRail("Acme");

    await wait(15_000);
    expect(engine.requests.filter(({ method }) => method === "ping")).toHaveLength(1);
    engine.answering = false;
    await wait(59_999);
    expect(engine.sockets).toHaveLength(1);
    await wait(1);
    expect(engine.sockets[0]?.readyState).toBe(FakeSocket.CLOSED);
    expect(screen.queryByRole("status", { name: "Reconnecting" })).not.toBeInTheDocument();

    engine.answering = true;
    await wait(1_000);
    expect(engine.sockets).toHaveLength(2);
    expect(screen.queryByRole("status", { name: "Reconnecting" })).not.toBeInTheDocument();
  });

  it("a message to a session Atlas no longer has says so, and the next starts a new one", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Hi{Enter}");
    const first = await engine.nextRun();
    await engineDoes(() => first.complete("Hello."));

    engine.discard(first.sessionId);
    await user.type(messageBox(), "Still there?{Enter}");

    await waitFor(() =>
      expect(within(sessionLog()).getByRole("alert")).toHaveTextContent(
        "Atlas no longer has this session. Send again to start a new one.",
      ),
    );
    await user.type(messageBox(), "Still there?{Enter}");
    const run = await engine.nextRun();
    expect([first.sessionId, run.sessionId]).toEqual(["session-1", "session-2"]);
  });
});
