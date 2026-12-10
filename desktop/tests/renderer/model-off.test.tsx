// With the model off or Atlas unreachable, the app tells the truth.
import { focusManager } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { healthOf } from "../../src/renderer/api/engine-connectors";
import { MODEL_OFF_ANSWER } from "../../src/renderer/app/page-ask/use-page-ask";
import { phrasesSaid } from "../../src/renderer/store/say";
import { FakeAccount } from "./fake-bridge";
import { FakeDocuments, type FakeDocument } from "./fake-documents";
import { FakeEngine } from "./fake-engine";
import { WAITING } from "../../preview/world-cards";
import { openMainWindow, railTo, searchTo, signIn } from "./open-main-window";

const NOW = new Date(2026, 9, 9, 9, 30);
const DOCS: FakeDocument[] = [
  {
    id: "brief-fri",
    kind: "morning",
    title: "Your Friday brief",
    hoursAgo: 3,
    sections: [{ key: "lead", label: "Top priority", lines: ["Call Acme before noon."] }],
  },
];
const PROBLEM = "Atlas's model isn't set up on its server yet.";
const EMAIL = (() => {
  const email = WAITING.find((card) => card.kind === "email.send");
  if (!email) throw new Error("The preview world has an email draft");
  return email;
})();

const healthReads = (engine: FakeEngine) =>
  engine.requests.filter((request) => request.method === "model.health").length;

afterEach(() => {
  vi.useRealTimers();
  signIn.verdict = "signed-in";
});

describe("one flag", () => {
  it("a connection's alert is kind connection", () => {
    const alert = healthOf([
      {
        id: "slack",
        name: "Slack",
        shelf: "messaging",
        connections: [
          {
            id: "conn-1",
            provider: "slack",
            address: "dana@northwind.io",
            state: "needs_reconnect",
            problem: "Slack no longer accepts Atlas's sign-in.",
          },
        ],
      } as never,
    ]);
    expect(alert?.kind).toBe("connection");
  });

  it("the model's alert is kind model, and the window's root carries data-model-off", async () => {
    const engine = new FakeEngine();
    engine.modelProblem = { problem: PROBLEM, since: 1, fix: "ours" };
    await openMainWindow({ engine });
    expect(await screen.findByText("Atlas can't reach its AI model.")).toBeInTheDocument();
    await waitFor(() => expect(document.querySelector("[data-model-off]")).not.toBeNull());
  });

  it("on the Own-key plan, the line says Atlas needs the user's key, in the engine's words", async () => {
    const engine = new FakeEngine();
    engine.modelProblem = {
      problem: "Your plan runs on your own AI key, and none is saved yet.",
      since: 1,
      fix: "yours",
    };
    await openMainWindow({ engine });
    expect(await screen.findByText("Atlas needs your AI key.")).toBeInTheDocument();
  });

  it("on a self-hosted Atlas with no AI chosen, the line names the subscriptions and the key, and opens Settings › Language", async () => {
    const engine = new FakeEngine();
    engine.modelKey.noKeyFile();
    engine.modelProblem = {
      problem:
        "Atlas has no AI to run on yet. Add your own AI key, or choose your Claude or ChatGPT subscription, in Settings › Language.",
      since: 1,
      fix: "yours",
    };
    await openMainWindow({ engine });

    expect(await screen.findByText("Atlas has no AI to run on yet.")).toBeInTheDocument();
    expect(screen.getByRole("status", { name: "Atlas's health" })).toHaveTextContent(
      "Atlas has no AI to run on yet. Choose your Claude or ChatGPT subscription, or add your own AI key, in Settings › Language.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Open Settings › Models" }));
    expect(await screen.findByRole("region", { name: "Models" })).toBeInTheDocument();
  });

  it("on a Claude subscription that can't run, the line names it and what fixes it", async () => {
    const engine = new FakeEngine();
    engine.modelKey.noKeyFile();
    engine.modelKey.view = {
      ...engine.modelKey.view,
      use: "claude-subscription",
      subscription: { name: "claude", since: 1, sign_in: "program", in_config: false, note: null },
    };
    engine.modelProblem = {
      problem:
        "Atlas can't use your Claude subscription: Claude Code isn't signed in. Run `claude` once to sign in, or choose another in Settings › Language.",
      since: 1,
      fix: "yours",
    };
    await openMainWindow({ engine });

    expect(
      await screen.findByText("Atlas can't use your Claude subscription."),
    ).toBeInTheDocument();
    expect(screen.getByRole("status", { name: "Atlas's health" })).toHaveTextContent(
      "Claude Code isn't signed in. Run `claude` once to sign in, or choose another in Settings › Language.",
    );
    expect(screen.queryByText(/AI key/)).toBeNull();
    expect(screen.getByRole("button", { name: "Open Settings › Models" })).toBeInTheDocument();
  });

  it("when a ChatGPT subscription hits its usage limit, Home shows the inline banner under the greeting and TopBar avoids duplicating it", async () => {
    const engine = new FakeEngine();
    engine.modelKey.noKeyFile();
    engine.modelKey.view = {
      ...engine.modelKey.view,
      use: "chatgpt-subscription",
      subscription: { name: "chatgpt", since: 1, sign_in: "program", in_config: false, note: null },
    };
    const resetsAt = Math.floor(Date.now() / 1000) + 3600;
    engine.modelProblem = {
      problem:
        "Your ChatGPT plan has reached its Codex usage limit for now. Send this again once it resets.",
      since: 1,
      fix: "yours",
      kind: "plan_limit",
      resets_at: resetsAt,
    };
    const { user } = await openMainWindow({ engine });

    expect(
      await screen.findByText("Your ChatGPT subscription hit its usage limit."),
    ).toBeInTheDocument();
    expect(document.querySelector("[data-model-banner]")).not.toBeNull();
    expect(document.querySelector("[data-bar-line]")).toBeNull();
    expect(screen.getByRole("status", { name: "Atlas's health" })).toHaveTextContent(/Resets /);
    expect(screen.getByRole("button", { name: "Switch model" })).toBeInTheDocument();

    // Navigating away from Home hands the compact line back to TopBar.
    await searchTo(user, "Documents");
    expect(await screen.findByRole("heading", { level: 1, name: "Documents" })).toBeInTheDocument();
    expect(document.querySelector("[data-model-banner]")).toBeNull();
    expect(document.querySelector("[data-bar-line]")).not.toBeNull();
    expect(screen.getByRole("button", { name: "Switch model" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Switch model" }));
    expect(await screen.findByRole("region", { name: "Models" })).toBeInTheDocument();
  });

  it("when a Claude subscription hits its usage limit without a reset time, Home shows the banner cleanly", async () => {
    const engine = new FakeEngine();
    engine.modelKey.noKeyFile();
    engine.modelKey.view = {
      ...engine.modelKey.view,
      use: "claude-subscription",
      subscription: { name: "claude", since: 1, sign_in: "program", in_config: false, note: null },
    };
    engine.modelProblem = {
      problem:
        "Your Claude plan has reached its usage limit for now. Send this again once it resets.",
      since: 1,
      fix: "yours",
      kind: "plan_limit",
      resets_at: null,
    };
    await openMainWindow({ engine });

    expect(
      await screen.findByText("Your Claude subscription hit its usage limit."),
    ).toBeInTheDocument();
    expect(screen.getByRole("status", { name: "Atlas's health" })).toHaveTextContent(
      "Background work is paused until then, or switch models in Settings › Models.",
    );
    expect(screen.getByRole("status", { name: "Atlas's health" })).not.toHaveTextContent(/Resets /);
  });
});

describe("a guest's used-up free week allowance", () => {
  it("says so in the top bar, and its Start a plan pays from the app", async () => {
    const engine = new FakeEngine();
    engine.modelProblem = {
      problem: "Your free week's AI allowance is used up.",
      since: 1,
      allowance_used: true,
      fix: "ours",
    };
    const account = new FakeAccount(null, null);
    await openMainWindow({ engine, bridge: { account: account.bridge } });

    expect(
      await screen.findByText("Your free week's AI allowance is used up."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Atlas can't reach its AI model.")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Start a plan" }));
    expect([account.plansStarted, account.plansOpened]).toEqual([1, 0]);
  });
});

describe("the examples need the model", () => {
  it("with the flag off Documents prints one example and registers it", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({
      engine,
      sources: new FakeDocuments(DOCS, NOW).sources,
    });
    await searchTo(user, "Documents");
    await screen.findByRole("heading", { level: 1, name: "Documents" });
    await screen.findByRole("button", { name: "“What files do I have?”" });
    expect(phrasesSaid("What files do I have?")).toHaveLength(1);
  });

  it("with the flag on it prints none and registers none; once the model is back, they return", async () => {
    const engine = new FakeEngine();
    engine.modelProblem = { problem: PROBLEM, since: 1, fix: "ours" };
    const { user } = await openMainWindow({
      engine,
      sources: new FakeDocuments(DOCS, NOW).sources,
    });
    await searchTo(user, "Documents");
    const title = await screen.findByRole("heading", { level: 1, name: "Documents" });
    await waitFor(() => expect(document.querySelector("[data-model-off]")).not.toBeNull());
    expect(screen.queryByRole("group", { name: "Things to say" })).toBeNull();
    expect(phrasesSaid("What files do I have?")).toHaveLength(0);

    // The engine's next try works: a fresh read (the window's focus) clears the flag with no reload.
    engine.modelProblem = { problem: null, since: null, fix: "ours" };
    act(() => {
      focusManager.setFocused(false);
      focusManager.setFocused(true);
    });
    await waitFor(() => expect(document.querySelector("[data-model-off]")).toBeNull());
    await screen.findByRole("button", { name: "“What files do I have?”" });
    expect(screen.getByRole("heading", { level: 1, name: "Documents" })).toBe(title);
  });

  it("Home draws no door line with the flag on", async () => {
    const engine = new FakeEngine();
    engine.modelProblem = { problem: PROBLEM, since: 1, fix: "ours" };
    await openMainWindow({ engine });
    await waitFor(() => expect(document.querySelector("[data-model-off]")).not.toBeNull());
    expect(document.querySelector("[data-home-invitation]")).toHaveAttribute(
      "data-home-invitation",
      "none",
    );
    const printed = screen
      .queryAllByText("“What did you do today?”")
      .filter((each) => !each.closest("[hidden]"));
    expect(printed).toEqual([]);
  });

  it("Needs you's empty screen offers no question to ask with the flag on", async () => {
    const engine = new FakeEngine();
    engine.modelProblem = { problem: PROBLEM, since: 1, fix: "ours" };
    const { user } = await openMainWindow({ engine });
    await waitFor(() => expect(document.querySelector("[data-model-off]")).not.toBeNull());
    await railTo(user, /^Needs you/);

    expect(await screen.findByText("Nothing is stopping Atlas.")).toBeInTheDocument();
    expect(screen.queryByText("“What did you do today?”")).toBeNull();
  });

  it("an ask box answers in place and keeps the words", async () => {
    const engine = new FakeEngine();
    engine.modelProblem = { problem: PROBLEM, since: 1, fix: "ours" };
    const { user } = await openMainWindow({ engine });
    await waitFor(() => expect(document.querySelector("[data-model-off]")).not.toBeNull());
    const box = screen.getByRole("textbox", { name: "Ask Atlas" });
    await user.type(box, "Who signs off on Acme?{Enter}");
    expect(await screen.findByText(MODEL_OFF_ANSWER)).toBeVisible();
    expect(box).toHaveValue("Who signs off on Acme?");
  });
});

describe("the engine says the model changed", () => {
  it("the line comes and goes as the engine names the model page, with no chat, focus or timer", async () => {
    const engine = new FakeEngine();
    engine.pages.follows = ["connections", "model", "browser"];
    await openMainWindow({ engine });
    await waitFor(() => expect(healthReads(engine)).toBeGreaterThan(0));
    expect(document.querySelector("[data-model-off]")).toBeNull();

    engine.modelProblem = { problem: PROBLEM, since: 1, fix: "ours" };
    act(() => engine.pages.changed(["model"]));
    expect(await screen.findByText("Atlas can't reach its AI model.")).toBeInTheDocument();

    engine.modelProblem = { problem: null, since: null, fix: "ours" };
    act(() => engine.pages.changed(["model"]));
    await waitFor(() => expect(document.querySelector("[data-model-off]")).toBeNull());
  });
});

describe("a fresh read", () => {
  it("a reply that failed reads the model's health once more", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });
    await user.type(screen.getByRole("textbox", { name: "Ask Atlas" }), "Hello{Enter}");
    const run = await engine.nextRun();
    await waitFor(() => expect(healthReads(engine)).toBeGreaterThan(0));
    const before = healthReads(engine);
    engine.modelProblem = { problem: PROBLEM, since: 1, fix: "ours" };
    act(() =>
      engine.endRun(run.sessionId, {
        status: "error",
        text: "",
        error: PROBLEM,
        usage: { input_tokens: 0, output_tokens: 0 } as never,
      }),
    );
    await waitFor(() => expect(healthReads(engine)).toBe(before + 1));
    expect(await screen.findByText("Atlas can't reach its AI model.")).toBeInTheDocument();
  });
});

function stuckCard(engine: FakeEngine) {
  const card = {
    ...structuredClone(EMAIL),
    id: "card-stuck",
    proposed_at: Date.now() / 1000 - 600,
    status: "failed" as const,
    lifecycle: {
      status: "failed" as const,
      problem: "Gmail said the address bounced.",
      stuck: true,
    },
  };
  engine.cards.set(card.id, card);
}

describe("a lit card with the model off", () => {
  it("still prints its own words: an exact phrase needs no model", async () => {
    const engine = new FakeEngine();
    engine.modelProblem = { problem: PROBLEM, since: 1, fix: "ours" };
    stuckCard(engine);
    await openMainWindow({ engine });
    await waitFor(() => expect(document.querySelector("[data-model-off]")).not.toBeNull());
    await waitFor(() => expect(document.querySelector("[data-card-say]")).not.toBeNull());
    expect(document.querySelector("[data-home-invitation]")).toHaveAttribute(
      "data-home-invitation",
      "card",
    );
  });
});

describe("Atlas unreachable", () => {
  it("main keys wait from 2 s out of reach, with the line; a drop healed sooner changes nothing", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const engine = new FakeEngine();
    stuckCard(engine);
    await openMainWindow({ engine });
    await waitFor(() => expect(document.querySelector("[data-main-key]")).not.toBeNull());
    await act(() => vi.advanceTimersByTimeAsync(500));
    const keys = () => [...document.querySelectorAll<HTMLButtonElement>("[data-main-key]")];
    const line = () => screen.queryByRole("status", { name: "Reconnecting" });
    signIn.verdict = "unreachable";
    engine.refusing = true;
    await act(async () => engine.drop());
    await act(() => vi.advanceTimersByTimeAsync(1_900));
    expect(line()).toBeNull();
    expect(keys().every((key) => !key.disabled)).toBe(true);
    await act(() => vi.advanceTimersByTimeAsync(150));
    expect(line()).toHaveTextContent("Reconnecting to Atlas…");
    expect(keys().length).toBeGreaterThan(0);
    expect(keys().every((key) => key.disabled)).toBe(true);
  });

  it("says so in the top bar, and every main key waits, keeping its width", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const engine = new FakeEngine();
    stuckCard(engine);
    await openMainWindow({ engine });
    await waitFor(() => expect(document.querySelector("[data-main-key]")).not.toBeNull());
    await act(() => vi.advanceTimersByTimeAsync(500));
    const before = [...document.querySelectorAll("[data-main-key]")].map((key) => key.outerHTML);
    signIn.verdict = "unreachable";
    engine.refusing = true;
    await act(async () => engine.drop());
    await act(() => vi.advanceTimersByTimeAsync(3_000));
    expect(screen.getByRole("status", { name: "Reconnecting" })).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(18_000));
    const line = screen.getByRole("status", { name: "Offline" });
    expect(line).toHaveTextContent("Atlas can't be reached. Showing what it last had.");
    expect(line.closest("header")).not.toBeNull();
    const main = [...document.querySelectorAll("[data-main-key]")];
    expect(main.length).toBeGreaterThan(0);
    for (const key of main) {
      expect(key).toBeDisabled();
    }
    expect(main.map((key) => key.outerHTML.replace(/ disabled=""/, ""))).toEqual(before);
    expect(document.querySelector("[data-card-say]")).toBeNull();
    expect(document.querySelector("main [data-skeleton], main [aria-busy='true']")).toBeNull();
    fireEvent.focus(window);
  });
});
