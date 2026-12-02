// First-discovery progress and ordinary Home cards through the main-window boundary.
import { act, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { atlasWork } from "./fake-atlas-work";
import { openMainWindow, shownCard } from "./open-main-window";
import { discoveryWords } from "../../src/renderer/api/first-discovery";

it("keeps Home usable and says it is investigating rather than implying nothing needs attention", async () => {
  const engine = new FakeEngine();
  engine.discovery = {
    state: "investigating",
    started_at: 1791558000,
    window_after: 1788966000,
    first_card_at: null,
    target_at: 1791559800,
    findings: [],
    accounts: [],
  };
  await openMainWindow({ engine });
  expect(await screen.findByText("Atlas is reading your recent conversations.")).toBeVisible();
  expect(screen.queryByText("Nothing needs you right now.")).toBeNull();
  expect(screen.getByRole("navigation", { name: "Atlas" })).toBeVisible();
  expect(screen.queryByRole("button", { name: /attach.*proposal|give.*task/i })).toBeNull();
});

it("asking for the user's email, Home offers the one key that connects it", async () => {
  // Live 2026-10-24 Home said "Connect your email so I can look for useful work." with nothing
  // to press.
  const engine = new FakeEngine();
  engine.discovery = {
    state: "waiting",
    started_at: null,
    window_after: null,
    first_card_at: null,
    target_at: null,
    findings: [],
    accounts: [],
  };
  const { user } = await openMainWindow({ engine });
  expect(await screen.findByText("Connect your email and Atlas starts looking.")).toBeVisible();

  // The key draws once the Account and connectors are read (ConnectMail, merged from main), which
  // can land after the sentence under load: wait for it (merge B2; failed 2 of 2 full runs).
  await user.click(await screen.findByRole("button", { name: "Connect email" }));

  expect(await screen.findByRole("dialog", { name: "Connect Google" })).toBeVisible();
});

it("with mail already connected, Home never asks for it, though the check hasn't started", async () => {
  // Live 2026-11-03 Home said "Connect your email…" with Gmail connected, where the check never
  // started (the engine's `waiting` is "not started", not "no mail").
  const engine = new FakeEngine();
  engine.rep = { ...engine.rep, mailbox: { provider: "google", address: "rep@acme.com" } };
  engine.discovery = {
    state: "waiting",
    started_at: null,
    window_after: null,
    first_card_at: null,
    target_at: null,
    findings: [],
    accounts: [],
  };
  await openMainWindow({ engine });
  // Nothing needs the user and nothing today: Home's empty line (R29).
  expect(await screen.findByText("Atlas hasn't found anything yet today.")).toBeVisible();
  expect(screen.queryByText(/Connect your email/)).toBeNull();
  expect(screen.queryByRole("button", { name: "Connect email" })).toBeNull();
});

it("a finished check that found nothing leaves Home as any day's, with no note of it", async () => {
  // The rep, 2026-10-20: "Looking at the 30 days before you connected email…" stayed on Home.
  const engine = new FakeEngine();
  engine.discovery = {
    state: "empty",
    started_at: 1791558000,
    window_after: 1788966000,
    first_card_at: null,
    target_at: 1791559800,
    findings: [],
    accounts: [
      { connection_id: "c1", address: "rep@acme.com", checked: 35, complete: true, problem: null },
    ],
  };
  await openMainWindow({ engine });
  // Nothing needs the user and nothing today: Home's empty line (R29).
  expect(await screen.findByText("Atlas hasn't found anything yet today.")).toBeVisible();
  expect(screen.queryByText(/30 days before you connected/i)).toBeNull();
  expect(screen.queryByText(/nothing requiring action/i)).toBeNull();
});

it.each([
  ["partial", "Atlas read some of your mail. The rest isn't available yet."],
  ["retry", "Atlas couldn't finish reading your mail. It tries again when mail is available."],
  ["paused", "Reading your recent conversations is paused."],
] as const)("shows an honest %s state without a required question", async (state, words) => {
  const engine = new FakeEngine();
  engine.discovery = {
    state,
    started_at: 1791558000,
    window_after: 1788966000,
    first_card_at: null,
    target_at: 1791559800,
    findings: [],
    accounts: [],
  };
  await openMainWindow({ engine });
  expect(await screen.findByText(words)).toBeVisible();
  expect(screen.queryByText("Nothing needs you right now.")).toBeNull();
  expect(screen.queryByRole("heading", { name: /what.*need|attach.*file/i })).toBeNull();
});

it("records a normal result as seen only when its Home card enters a visible viewport", async () => {
  const observed: IntersectionObserverCallback[] = [];
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      constructor(callback: IntersectionObserverCallback) {
        observed.push(callback);
      }
      observe() {}
      disconnect() {}
    },
  );
  const engine = new FakeEngine();
  atlasWork(engine, "pilot", {
    title: "Your buyer is waiting for pricing",
    communication:
      "Sarah asked for pilot pricing. [Read conversation](https://mail.google.com/mail/u/0/#all/pilot)",
    evidence: ["We want to start the pilot. Please send pricing."],
    category: "grow",
  });
  engine.discovery = {
    state: "ready",
    started_at: 1791558000,
    window_after: 1788966000,
    first_card_at: 1791558060,
    target_at: 1791559800,
    accounts: [],
    findings: [
      {
        task_id: "pilot",
        connection_id: "google-1",
        thread_id: "pilot",
        message_id: "pilot-1",
        kind: "request",
        quote: "We want to start the pilot. Please send pricing.",
        published_at: 1791558060,
        seen_at: null,
      },
    ],
  };
  await openMainWindow({ engine });
  expect(await shownCard("Your buyer is waiting for pricing")).toBeVisible();
  await waitFor(() => expect(observed.length).toBeGreaterThan(0));
  expect(engine.discoveriesSeen).toEqual([]);
  const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
  await act(async () => {
    observed.at(-1)?.(
      [{ isIntersecting: true } as IntersectionObserverEntry],
      {} as IntersectionObserver,
    );
  });
  expect(engine.discoveriesSeen).toEqual([]);
  visibility.mockReturnValue("visible");
  await act(async () => {
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await waitFor(() => expect(engine.discoveriesSeen).toEqual(["pilot"]));
  await act(async () => {
    document.dispatchEvent(new Event("visibilitychange"));
  });
  expect(engine.discoveriesSeen).toEqual(["pilot"]);
  visibility.mockRestore();
  vi.unstubAllGlobals();
});

// First run (FIX-SPEC-R5 R30, REDESIGN-R5 14): nothing connected and nothing today, Home is the
// orb, one sentence and Connect email as its one main key; no ask box, no doors, no sections.
it("first run is one sentence and one key, twelve words or fewer", async () => {
  const engine = new FakeEngine();
  engine.discovery = {
    state: "waiting",
    started_at: null,
    window_after: null,
    first_card_at: null,
    target_at: null,
    findings: [],
    accounts: [],
  };
  await openMainWindow({ engine });
  await screen.findByText("Connect your email and Atlas starts looking.");
  const main = screen.getByRole("main");
  await waitFor(() => expect(main.querySelector("[data-first-run]")).not.toBeNull());
  const keys = within(main)
    .getAllByRole("button")
    .filter((key) => !key.closest("[hidden]"));
  expect(keys.map((key) => key.textContent)).toEqual(["Connect email"]);
  expect(keys[0]).toHaveAttribute("data-main-key");
  expect(within(main).queryByRole("textbox")).toBeNull();
  expect(main.textContent).not.toMatch(/What did you do today|Hold/);
  // Words as words.js counts them: every text node shown, a run of letters is a word.
  const shown = [...main.querySelectorAll("h1, p, button")]
    .filter((node) => !node.closest("[hidden]"))
    .map((node) => node.textContent ?? "")
    .join(" ");
  expect(shown.match(/[\p{L}\p{N}][\p{L}\p{N}.,:'’%-]*/gu)?.length ?? 0).toBeLessThanOrEqual(12);
});

it("while the first look runs, Home is the orb at work and its words alone", async () => {
  const engine = new FakeEngine();
  engine.discovery = {
    state: "investigating",
    started_at: 1791558000,
    window_after: 1788966000,
    first_card_at: null,
    target_at: 1791559800,
    findings: [],
    accounts: [],
  };
  await openMainWindow({ engine });
  expect(await screen.findByText("Atlas is reading your recent conversations.")).toBeVisible();
  const main = screen.getByRole("main");
  await waitFor(() =>
    expect(main.querySelector("[data-first-run]")).toHaveAttribute("data-first-run", "looking"),
  );
  expect(within(main).queryByRole("textbox")).toBeNull();
});

// R87: one voice per place. Home's discovery lines have Atlas as their subject, as every page line
// does; "I" belongs to Atlas's messages in a chat.
it("says every discovery state with Atlas as its subject, never I", () => {
  const states = ["waiting", "investigating", "ready", "partial", "retry", "paused"] as const;
  const lines = states.map((state) =>
    discoveryWords({
      state,
      started_at: 1791558000,
      window_after: 1788966000,
      first_card_at: null,
      target_at: 1791559800,
      findings: state === "ready" ? [{ task_id: "t", seen_at: null } as never] : [],
      accounts: [],
    }),
  );
  expect(lines).toEqual([
    "Connect your email and Atlas starts looking.",
    "Atlas is reading your recent conversations.",
    "Atlas found work in your recent conversations.",
    "Atlas read some of your mail. The rest isn't available yet.",
    "Atlas couldn't finish reading your mail. It tries again when mail is available.",
    "Reading your recent conversations is paused.",
  ]);
  for (const line of lines) expect(line).not.toMatch(/\bI('m|'ve|'ll)?\b/);
});
