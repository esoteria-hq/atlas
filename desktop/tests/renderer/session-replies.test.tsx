// The Session page (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { version } from "../../package.json";
import { BEARER_SUBPROTOCOL, CLIENT_VERSION_SUBPROTOCOL } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { FakeSocket } from "./fake-socket";
import { signIn, statuses } from "./open-main-window";
import {
  engineDoes,
  openFromRail,
  openSessionPage,
  openTeammateSession,
  sessionCalls,
  sessionLog,
  wait,
} from "./open-session";

const CLAUDE_SIGNED_OUT =
  "Atlas can't use your Claude subscription: Claude Code isn't signed in. Run `claude` once to sign in, or choose another in Settings › Language.";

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
    const { user, messageBox } = await openTeammateSession(engine);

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
    const { user, messageBox } = await openTeammateSession(engine);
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

  it("a reply that ends with an error keeps what was written and shows a calm interrupted card with Try again", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Draft the Acme follow-up{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() => run.delta("Here is a draft"));
    await engineDoes(() =>
      run.fail("Atlas's model had a problem on its side. Try again in a moment."),
    );

    const log = within(sessionLog());
    expect(log.getByText("Here is a draft")).toBeInTheDocument();
    expect(log.getByText("Reply interrupted")).toBeInTheDocument();
    expect(log.getByRole("alert")).toHaveTextContent(
      "Atlas's model had a problem on its side. Try again in a moment.",
    );
    expect(log.queryByText(/Atlas couldn't finish this reply/)).toBeNull();
    expect(log.getByRole("button", { name: "Try again" })).toBeEnabled();
    await user.type(messageBox(), "Try again");
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  });

  it("a technical provider error tucks raw jargon into Details and offers Try again and Language settings", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Cheapest flight from Bangalore to Goa{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() =>
      run.fail(
        "Codex started a tool of its own, which Atlas doesn't allow, so Atlas stopped this turn. Send it again, or switch back to a key in Settings > Language.",
      ),
    );

    const log = within(sessionLog());
    expect(log.getByText("Reply interrupted")).toBeInTheDocument();
    expect(log.getByRole("alert")).toHaveTextContent(
      "Something went wrong with the selected AI provider before Atlas finished.",
    );
    expect(log.getByText("Details")).toBeInTheDocument();
    expect(
      log.getByText(/Codex started a tool of its own, which Atlas doesn't allow/),
    ).toBeInTheDocument();
    expect(log.getByRole("button", { name: "Try again" })).toBeEnabled();
    await user.click(log.getByRole("button", { name: "Language settings" }));
    expect(await screen.findByRole("region", { name: "Models" })).toBeInTheDocument();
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

  it("a reply held for the user's own AI key says to add it in Settings › Language", async () => {
    const engine = new FakeEngine();
    engine.modelKey.onPlan("own-key");
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Draft the Acme follow-up{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() =>
      run.fail("Atlas needs your AI key. Add one in Settings › Language.", {
        held: true,
        reason: "your_key",
      }),
    );

    expect(await within(sessionLog()).findByRole("alert")).toHaveTextContent(
      /^Atlas needs your AI key to answer this\. Add it in Settings › Language\.$/,
    );
  });

  it("with no AI chosen on a self-hosted Atlas, a held reply names the subscriptions and the key, and opens Settings › Language", async () => {
    const engine = new FakeEngine();
    engine.modelKey.noKeyFile();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "ok how do i make it use my chatgpt{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() =>
      run.fail(
        "Atlas has no AI to run on yet. Add your own AI key, or choose your Claude or ChatGPT subscription, in Settings › Language.",
        { held: true, reason: "your_key" },
      ),
    );

    const log = within(sessionLog());
    expect(await log.findByRole("alert")).toHaveTextContent(
      /^Atlas has no AI to run on yet\. Choose your Claude or ChatGPT subscription, or add your own AI key, in Settings › Language\.$/,
    );
    await user.click(log.getByRole("button", { name: "Open Settings › Language" }));
    expect(await screen.findByRole("region", { name: "Models" })).toBeInTheDocument();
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
        "Atlas has no AI to run on yet. Add your own AI key, or choose your Claude or ChatGPT subscription, in Settings › Language.",
        { held: true, reason: "your_key" },
      ),
    );

    expect(await within(sessionLog()).findByRole("alert")).toHaveTextContent(
      /^Atlas has no AI to run on yet\. Choose your Claude or ChatGPT subscription, or add your own AI key, in Settings › Language\.$/,
    );
  });

  it("a held reply shows its line and its button together, not the button while Settings › Language is read", async () => {
    const engine = new FakeEngine();
    engine.modelKey.noKeyFile();
    const pendingReads: Array<() => void> = [];
    const read = engine.handlers["model_key.get"];
    engine.handlers["model_key.get"] = (params, exchange) => {
      pendingReads.push(() => read(params, exchange));
    };
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "ok how do i make it use my chatgpt{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() =>
      run.fail("Atlas has no AI to run on yet.", { held: true, reason: "your_key" }),
    );

    const log = within(sessionLog());
    expect(log.queryByRole("alert")).toBeNull();
    expect(log.queryByRole("button", { name: "Open Settings › Language" })).toBeNull();
    await engineDoes(() => {
      for (const answer of pendingReads.splice(0)) answer();
    });
    expect(await log.findByRole("alert")).toBeInTheDocument();
    expect(log.getByRole("button", { name: "Open Settings › Language" })).toBeInTheDocument();
  });

  it("on the Own-key plan, the held reply's button opens Settings › Language too", async () => {
    const engine = new FakeEngine();
    engine.modelKey.onPlan("own-key");
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Draft the Acme follow-up{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() =>
      run.fail("Atlas needs your AI key. Add one in Settings › Language.", {
        held: true,
        reason: "your_key",
      }),
    );

    await user.click(
      await within(sessionLog()).findByRole("button", { name: "Open Settings › Language" }),
    );
    expect(await screen.findByRole("region", { name: "Models" })).toBeInTheDocument();
  });

  it("on a Claude subscription that can't run, a failed reply names it and what fixes it, and opens Settings › Language", async () => {
    const engine = new FakeEngine();
    onClaude(engine);
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "ok how do i make it use my chatgpt{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() => run.fail(CLAUDE_SIGNED_OUT, { reason: "your_key" }));

    const log = within(sessionLog());
    expect((await log.findByRole("alert")).textContent).toBe(CLAUDE_SIGNED_OUT);
    await user.click(log.getByRole("button", { name: "Open Settings › Language" }));
    expect(await screen.findByRole("region", { name: "Models" })).toBeInTheDocument();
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

  it("skips pings while traffic flows, pings once silent for 15 s, and reconnects after 60 s", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "Hi"]], "Acme");
    await openSessionPage(engine);
    await openFromRail("Acme");

    await wait(15_000);
    expect(engine.requests.filter(({ method }) => method === "ping")).toHaveLength(0);
    engine.answering = false;
    await wait(15_000);
    expect(engine.requests.filter(({ method }) => method === "ping")).toHaveLength(1);
    await wait(44_999);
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
