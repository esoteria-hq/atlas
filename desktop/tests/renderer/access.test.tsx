// Whether Atlas can be reached: the checking and offline banner, the Signed out takeover and the
// health line.
import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { AtlasBridge } from "../../src/preload/bridge";
import { HIDDEN_MS, SOON_MS } from "../../src/renderer/store/reach";
import { LONGEST_WAIT_MS, NETWORK_BACK_MS } from "../../src/shared/redial";
import {
  OFFLINE_AFTER_MS,
  SAY_OUT_OF_REACH_MS,
  STALLED_OFFLINE_AFTER_MS,
} from "../../src/shared/reach";
import { FakeDocuments } from "./fake-documents";
import { FakeEngine } from "./fake-engine";
import {
  composeSocket,
  main,
  openMainWindow,
  signIn,
  statuses,
  windowShown,
} from "./open-main-window";
import { wait } from "./open-session";

const banner = (name: string) => screen.queryByRole("status", { name });
const BACK_WITHIN_MS = SOON_MS + NETWORK_BACK_MS;
const LONG_OFFLINE_MS = 5 * LONGEST_WAIT_MS;

describe("reaching Atlas", () => {
  it("a drop says Reconnecting, Atlas is offline only once it has been out of reach 20 s, and back when it answers", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    await openMainWindow({ engine });
    signIn.verdict = "unreachable";
    engine.refusing = true;

    await act(async () => engine.drop());
    await wait(0);
    expect(banner("Reconnecting")).not.toBeInTheDocument();
    await wait(SAY_OUT_OF_REACH_MS);
    expect(banner("Reconnecting")).toHaveTextContent("Reconnecting to Atlas…");

    await wait(OFFLINE_AFTER_MS - SAY_OUT_OF_REACH_MS - 1);
    expect(banner("Reconnecting")).toBeInTheDocument();
    expect(banner("Offline")).not.toBeInTheDocument();
    await wait(1);
    expect(banner("Reconnecting")).not.toBeInTheDocument();
    expect(banner("Offline")).toHaveTextContent(
      "Atlas can't be reached. Showing what it last had.",
    );

    signIn.verdict = "signed-in";
    engine.refusing = false;
    await wait(BACK_WITHIN_MS);
    expect(banner("Offline")).not.toBeInTheDocument();
    expect(statuses()).toContain("Atlas is back.");
  });

  it("a quick engine restart never says offline", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    await openMainWindow({ engine });
    signIn.verdict = "unreachable";
    engine.refusing = true;

    await act(async () => engine.drop());
    await wait(OFFLINE_AFTER_MS / 2);
    expect(banner("Reconnecting")).toBeInTheDocument();
    expect(banner("Offline")).not.toBeInTheDocument();

    signIn.verdict = "signed-in";
    engine.refusing = false;
    await wait(BACK_WITHIN_MS);
    expect(banner("Reconnecting")).not.toBeInTheDocument();
    expect(statuses()).not.toContain("Atlas is back.");
  });

  it("while main's own socket answers, the window's drop says Checking connection here and the tray stays Connected", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    await openMainWindow({ engine });
    composeSocket("open");
    signIn.verdict = "unreachable";
    engine.refusing = true;

    await act(async () => engine.drop());
    await wait(SAY_OUT_OF_REACH_MS);
    expect(banner("Connecting")).toHaveTextContent("Connecting to Atlas…");
    expect(banner("Reconnecting")).not.toBeInTheDocument();
    expect(main.atlasReach.reach).toBe("open");

    composeSocket("reconnecting");
    await wait(0);
    expect(banner("Reconnecting")).toHaveTextContent("Reconnecting to Atlas…");
  });

  it("when main's own socket stays open while this window's socket stays down for 20 s, the banner moves from Connecting to Offline", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    await openMainWindow({ engine });
    composeSocket("open");
    signIn.verdict = "signed-in";
    engine.refusing = true;

    await act(async () => engine.drop());
    await wait(SAY_OUT_OF_REACH_MS);
    expect(banner("Connecting")).toHaveTextContent("Connecting to Atlas…");
    expect(main.atlasReach.reach).toBe("open");

    await wait(OFFLINE_AFTER_MS - SAY_OUT_OF_REACH_MS - 1);
    expect(banner("Connecting")).toBeInTheDocument();
    expect(banner("Offline")).not.toBeInTheDocument();

    await wait(1);
    expect(banner("Connecting")).not.toBeInTheDocument();
    expect(banner("Offline")).toHaveTextContent(
      "Atlas can't be reached. Showing what it last had.",
    );
    expect(main.atlasReach.reach).toBe("open");

    engine.refusing = false;
    await wait(LONGEST_WAIT_MS);
    expect(banner("Offline")).not.toBeInTheDocument();
    expect(banner("Connecting")).not.toBeInTheDocument();
  });

  it("when /health keeps answering signed-in while the chat socket refuses, backoff holds and the banner reaches Offline after a prolonged stall", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    engine.refusing = true;
    signIn.verdict = "signed-in";
    await openMainWindow({ engine });

    await wait(SOON_MS + SAY_OUT_OF_REACH_MS);
    expect(banner("Connecting")).toHaveTextContent("Connecting to Atlas…");

    await wait(STALLED_OFFLINE_AFTER_MS - SOON_MS - SAY_OUT_OF_REACH_MS - 1);
    expect(banner("Connecting")).toBeInTheDocument();
    expect(banner("Offline")).not.toBeInTheDocument();

    await wait(1);
    expect(banner("Connecting")).not.toBeInTheDocument();
    expect(banner("Offline")).toHaveTextContent(
      "Atlas can't be reached. Showing what it last had.",
    );

    const dialsBefore = engine.sockets.length;
    const checksBefore = signIn.asked;
    await wait(120_000);
    expect(engine.sockets.length - dialsBefore).toBeLessThanOrEqual(4);
    expect(signIn.asked - checksBefore).toBeLessThanOrEqual(25);
  });

  it("when main's own socket is back first, Offline goes at once, the window's socket dials now and Atlas is back once it opens", async () => {
    const random = vi.spyOn(Math, "random").mockReturnValue(0.5);
    try {
      vi.useFakeTimers();
      const engine = new FakeEngine();
      await openMainWindow({ engine });
      composeSocket("open");
      signIn.verdict = "unreachable";
      engine.refusing = true;
      await act(async () => engine.drop());
      composeSocket("reconnecting");
      await wait(OFFLINE_AFTER_MS);
      expect(banner("Offline")).toBeInTheDocument();

      engine.refusing = false;
      const dials = engine.sockets.length;
      composeSocket("open");
      await wait(0);
      expect(banner("Offline")).not.toBeInTheDocument();
      expect(banner("Connecting")).toBeInTheDocument();
      await wait(NETWORK_BACK_MS);
      expect(engine.sockets).toHaveLength(dials + 1);
      expect(banner("Connecting")).not.toBeInTheDocument();
      expect(statuses()).toContain("Atlas is back.");
    } finally {
      random.mockRestore();
    }
  });

  it("what Atlas couldn't read while it was out reads again when it's back", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2026, 9, 9, 15));
    const engine = new FakeEngine();
    const documents = new FakeDocuments(
      [{ id: "brief", kind: "morning", title: "Your Friday brief" }],
      new Date(),
    );
    documents.failing = true;
    await openMainWindow({ engine, sources: documents.sources });
    await wait(0);
    expect(screen.queryByRole("region", { name: "Updates" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Your Friday brief, / })).not.toBeInTheDocument();

    signIn.verdict = "unreachable";
    engine.refusing = true;
    await act(async () => engine.drop());
    await wait(OFFLINE_AFTER_MS);
    documents.failing = false;
    signIn.verdict = "signed-in";
    engine.refusing = false;
    await wait(BACK_WITHIN_MS);

    expect(statuses()).toContain("Atlas is back.");
    const written = screen.getByRole("region", { name: "Updates" });
    expect(
      within(written).getByRole("button", { name: /^Your Friday brief, / }),
    ).toBeInTheDocument();
  });

  it("a short drop that answers again says nothing more", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    await openMainWindow({ engine });

    await act(async () => engine.drop());
    await wait(BACK_WITHIN_MS);

    expect(banner("Reconnecting")).not.toBeInTheDocument();
    expect(statuses()).not.toContain("Atlas is back.");
  });

  it("after a long time offline, Atlas back is connected within a second and a quarter, not at the next of checks far apart", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    await openMainWindow({ engine });
    signIn.verdict = "unreachable";
    engine.refusing = true;
    await act(async () => engine.drop());
    await wait(LONG_OFFLINE_MS);
    expect(banner("Offline")).toBeInTheDocument();

    for (const back of [0, 300, 600, 900]) {
      await wait(back);
      signIn.verdict = "signed-in";
      engine.refusing = false;
      const dials = engine.sockets.length;
      await wait(BACK_WITHIN_MS);

      expect(engine.sockets).toHaveLength(dials + 1);
      expect(banner("Offline")).not.toBeInTheDocument();
      expect(banner("Reconnecting")).not.toBeInTheDocument();

      signIn.verdict = "unreachable";
      engine.refusing = true;
      await act(async () => engine.drop());
      await wait(LONG_OFFLINE_MS);
      expect(banner("Offline")).toBeInTheDocument();
    }
  });

  it("a hidden or minimised window checks only every 10 s while Atlas is out of reach, and at once when it's shown again", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    await openMainWindow({ engine });
    signIn.verdict = "unreachable";
    engine.refusing = true;
    await act(async () => engine.drop());
    await wait(OFFLINE_AFTER_MS);
    expect(banner("Offline")).toBeInTheDocument();

    windowShown(false);
    await wait(HIDDEN_MS);
    const asked = signIn.asked;
    await wait(6 * HIDDEN_MS);
    expect(signIn.asked - asked).toBe(6);

    signIn.verdict = "signed-in";
    engine.refusing = false;
    const dials = engine.sockets.length;
    windowShown(true);
    await wait(0);
    expect(signIn.asked - asked).toBe(7);
    await wait(NETWORK_BACK_MS);
    expect(engine.sockets).toHaveLength(dials + 1);
    expect(banner("Offline")).not.toBeInTheDocument();
  });

  it("a window shown while Atlas is out of reach checks every second", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    await openMainWindow({ engine });
    signIn.verdict = "unreachable";
    engine.refusing = true;
    await act(async () => engine.drop());
    await wait(OFFLINE_AFTER_MS);

    const asked = signIn.asked;
    await wait(10 * SOON_MS);
    expect(signIn.asked - asked).toBe(10);
  });

  it("when Atlas can't be reached as the window opens, it says so", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    engine.refusing = true;
    signIn.verdict = "unreachable";
    await openMainWindow({ engine });

    await wait(SOON_MS + SAY_OUT_OF_REACH_MS - 1);
    expect(banner("Connecting")).not.toBeInTheDocument();
    await wait(1);
    expect(banner("Connecting")).toBeInTheDocument();
    await wait(OFFLINE_AFTER_MS - SOON_MS - SAY_OUT_OF_REACH_MS - 1);
    expect(banner("Offline")).not.toBeInTheDocument();
    await wait(1);
    expect(banner("Offline")).toHaveTextContent(
      "Atlas can't be reached. Showing what it last had.",
    );
  });

  it("when the server refuses this computer's sign-in, Signed out takes the window until it doesn't", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    await openMainWindow({ engine });
    signIn.verdict = "signed-out";
    engine.refusing = true;

    await act(async () => engine.drop());
    await wait(0);
    expect(screen.getByRole("heading", { name: "This computer is signed out." })).toBeVisible();
    expect(screen.queryByRole("navigation", { name: "Atlas" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    await wait(0);
    expect(statuses()).toContain("Still signed out. Sign in to use Atlas here.");

    signIn.verdict = "signed-in";
    engine.refusing = false;
    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    await wait(0);
    expect(screen.getByRole("navigation", { name: "Atlas" })).toBeInTheDocument();
    await wait(BACK_WITHIN_MS);
    expect(statuses()).toContain("Atlas is back.");
  });

  it("a key refused from elsewhere forgets what was typed here but leaves the rest to a Sign out pressed here", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    const forget = vi.fn(async () => []);
    await openMainWindow({ engine });
    window.atlas.signIn = { ...window.atlas.signIn, forget };
    localStorage.setItem("atlas.card-draft.card-1.editor-1", "Hi Dana, Thursday works.");
    signIn.verdict = "signed-out";
    engine.refusing = true;

    await act(async () => engine.drop());
    await wait(0);
    expect(screen.getByRole("heading", { name: "This computer is signed out." })).toBeVisible();
    await wait(SOON_MS);

    expect(localStorage.getItem("atlas.card-draft.card-1.editor-1")).toBeNull();
    expect(forget).not.toHaveBeenCalled();
  });

  it("a computer whose sign-in the server refuses opens on Signed out", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    engine.refusing = true;
    signIn.verdict = "signed-out";
    await openMainWindow({ engine });

    await wait(SOON_MS);
    expect(screen.getByRole("heading", { name: "This computer is signed out." })).toBeVisible();
  });

  it("a computer never signed in opens on Welcome, with Continue with each provider", async () => {
    await openMainWindow({ server: null });

    expect(await screen.findByRole("heading", { name: "Welcome to Atlas" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Continue with Google" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Continue with Microsoft" })).toBeVisible();
    expect(screen.queryByRole("navigation", { name: "Atlas" })).not.toBeInTheDocument();
    expect(
      screen.getByText(
        "Your AI agent. It works through your mail, calendar and apps, and brings you what needs you.",
      ),
    ).toBeVisible();
    expect(
      screen.getByText(
        "Use your work account. Signing in only tells Atlas who you are; nothing is connected yet.",
      ),
    ).toBeVisible();
  });

  it("leads with Continue with Google, focused, its G in four colours", async () => {
    await openMainWindow({ server: null });
    const google = await screen.findByRole("button", { name: "Continue with Google" });
    expect(google).toHaveFocus();
    expect(google).toHaveClass("btn-primary");
    expect(screen.getByRole("button", { name: "Continue with Microsoft" })).not.toHaveClass(
      "btn-primary",
    );
    const colours = [...google.querySelectorAll("svg path")].map((path) =>
      path.getAttribute("fill"),
    );
    expect(colours).toEqual(["#EA4335", "#4285F4", "#FBBC05", "#34A853"]);
  });

  it("Sign in waits for the browser, then opens Atlas again signed in", async () => {
    let finish: (outcome: "signed-in") => void = () => undefined;
    const start = vi.fn(() => new Promise<"signed-in">((resolve) => (finish = resolve)));
    const reopen = vi.fn(async () => undefined);
    const { user } = await openMainWindow({ server: null });
    window.atlas.signIn = { ...window.atlas.signIn, start, reopen };

    await user.click(await screen.findByRole("button", { name: "Continue with Google" }));
    expect(await screen.findByText("Finish signing in in your browser.")).toBeVisible();
    expect(start).toHaveBeenCalledWith("google");
    await act(async () => finish("signed-in"));

    expect(reopen).toHaveBeenCalledTimes(1);
  });

  it("a sign-in that fails says so and offers it again", async () => {
    const { user } = await openMainWindow({ server: null });
    window.atlas.signIn = { ...window.atlas.signIn, start: async () => "failed" };

    await user.click(await screen.findByRole("button", { name: "Continue with Google" }));

    expect(statuses()).toContain("Atlas couldn't sign this computer in. Try again.");
    expect(screen.getByRole("button", { name: "Continue with Google" })).toBeVisible();
  });

  const breaks = (): Promise<never> => Promise.reject(new Error("No handler"));
  it.each<[string, Partial<AtlasBridge["signIn"]>]>([
    ["starting it", { start: breaks }],
    ["opening Atlas again", { start: async () => "signed-in", reopen: breaks }],
  ])("a sign-in that breaks while %s says so and offers it again", async (_, broken) => {
    const { user } = await openMainWindow({ server: null });
    window.atlas.signIn = { ...window.atlas.signIn, ...broken };

    await user.click(await screen.findByRole("button", { name: "Continue with Google" }));

    expect(await screen.findByRole("button", { name: "Continue with Google" })).toBeVisible();
    expect(statuses()).toContain("Atlas couldn't sign this computer in. Try again.");
    expect(screen.queryByText("Finish signing in in your browser.")).not.toBeInTheDocument();
  });

  it("Cancel stops waiting for the browser", async () => {
    let finish: (outcome: "cancelled") => void = () => undefined;
    const start = vi.fn(() => new Promise<"cancelled">((resolve) => (finish = resolve)));
    const cancel = vi.fn(async () => finish("cancelled"));
    const { user } = await openMainWindow({ server: null });
    window.atlas.signIn = { ...window.atlas.signIn, start, cancel };

    await user.click(await screen.findByRole("button", { name: "Continue with Google" }));
    await user.click(await screen.findByRole("button", { name: "Cancel" }));

    expect(cancel).toHaveBeenCalledTimes(1);
    expect(await screen.findByRole("button", { name: "Continue with Google" })).toBeVisible();
  });

  it("the health line names what needs fixing", async () => {
    await openMainWindow({
      sources: {
        health: async () => ({
          text: "Atlas lost access to your Google mail",
          detail: "Reconnect it so Atlas can keep drafting replies.",
          others: 1,
          kind: "connection",
          connector: null,
        }),
      },
    });

    expect(await screen.findByRole("status", { name: "Atlas's health" })).toHaveTextContent(
      "Atlas lost access to your Google mail and 1 more. Reconnect it so Atlas can keep drafting replies.",
    );
  });

  it("a lost connection is the top bar's one line and moves no page down", async () => {
    const before = (main: HTMLElement) =>
      Array.from(main.parentElement?.children ?? [])
        .slice(0, Array.from(main.parentElement?.children ?? []).indexOf(main))
        .map((element) => element.tagName);
    await openMainWindow({ sources: { health: async () => null } });
    const without = before(await screen.findByRole("main"));
    cleanup();

    await openMainWindow({
      sources: {
        health: async () => ({
          text: "Atlas lost access to Slack, dana@northwind.io in Northwind",
          detail: "Slack no longer accepts Atlas's sign-in.",
          others: 0,
          kind: "connection",
          connector: "slack-1",
          app: "Slack",
          account: "dana@northwind.io in Northwind",
        }),
      },
    });
    const line = await screen.findByRole("status", { name: "Atlas's health" });
    expect(line.closest("header")).not.toBeNull();
    expect(before(screen.getByRole("main"))).toEqual(without);
    const words = within(line).getByText("Atlas lost access to Slack.");
    expect(words).not.toHaveClass("font-medium");
    expect(words).toHaveClass("max-[1099px]:sr-only");
    expect(line).toHaveAttribute(
      "title",
      "Atlas lost access to Slack. dana@northwind.io in Northwind. Slack no longer accepts Atlas's sign-in.",
    );
    expect(within(line).getByRole("button", { name: "Reconnect Slack" })).toHaveAttribute(
      "title",
      "Atlas lost access to Slack.",
    );
    expect(within(line).getByRole("button", { name: "Dismiss" })).toBeInTheDocument();
    expect(screen.queryByRole("status", { name: "Needs you" })).toBeNull();
  });
});
