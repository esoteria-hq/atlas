// Whether Atlas can be reached: the banner while it is checking and once it is offline, "Atlas is
// back.", the Signed out takeover when the server refuses this computer's sign-in or it was never
// signed in, signing in from there through the browser, and the health line.
import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { AtlasBridge } from "../../src/preload/bridge";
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

/** Let `ms` pass on the fake clock, and what it set off land. */
const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const banner = (name: string) => screen.queryByRole("status", { name });

describe("reaching Atlas", () => {
  it("a drop says Reconnecting, Atlas is offline only once it has been out of reach 20 s, and back when it answers", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    await openMainWindow({ engine });
    signIn.verdict = "unreachable";
    engine.refusing = true;

    await act(async () => engine.drop());
    // R191 (merge B2): a drop says nothing for its first 2 s, then Reconnecting.
    await wait(0);
    expect(banner("Reconnecting")).not.toBeInTheDocument();
    await wait(2_000);
    expect(banner("Reconnecting")).toHaveTextContent("Reconnecting to Atlas…");

    await wait(17_000);
    expect(banner("Reconnecting")).toBeInTheDocument();
    expect(banner("Offline")).not.toBeInTheDocument();
    await wait(1_000);
    expect(banner("Reconnecting")).not.toBeInTheDocument();
    expect(banner("Offline")).toHaveTextContent(
      "Atlas can't be reached. Showing what it last had.",
    );

    signIn.verdict = "signed-in";
    engine.refusing = false;
    // A check within a second, and the socket's dial within 250 ms of its answer.
    await wait(1_250);
    expect(banner("Offline")).not.toBeInTheDocument();
    expect(statuses()).toContain("Atlas is back.");
  });

  // The real-app run 2026-11-10-18-51-52-20: the window said offline about 2 s after a restart.
  it("a quick engine restart never says offline", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    await openMainWindow({ engine });
    signIn.verdict = "unreachable";
    engine.refusing = true;

    await act(async () => engine.drop());
    await wait(15_000);
    expect(banner("Reconnecting")).toBeInTheDocument();
    expect(banner("Offline")).not.toBeInTheDocument();

    signIn.verdict = "signed-in";
    engine.refusing = false;
    await wait(2_000);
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
    await wait(5_000);
    // This chat isn't connected, though Atlas is: the tray reads main's one state.
    // R191: the window's first-connection line is "Connecting to Atlas…" (the tray keeps main's).
    expect(banner("Connecting")).toHaveTextContent("Connecting to Atlas…");
    expect(banner("Reconnecting")).not.toBeInTheDocument();
    expect(main.atlasReach.reach).toBe("open");

    composeSocket("reconnecting");
    await wait(0);
    expect(banner("Reconnecting")).toHaveTextContent("Reconnecting to Atlas…");
  });

  it("when main's own socket is back first, Offline goes at once, the window's socket dials now and Atlas is back once it opens", async () => {
    vi.useFakeTimers();
    // The window's dial once Atlas is reachable waits up to 250 ms at random (`redialWait`,
    // network-returned). Pinned to the middle, it lands 125 ms after main's socket is back: a draw
    // under 1 in 250 dialled in the very tick that asked it, so the socket was open before
    // "Connecting" could show (merge-queue run 44943410172).
    const spread = vi.spyOn(Math, "random").mockReturnValue(0.5);
    try {
      const engine = new FakeEngine();
      await openMainWindow({ engine });
      composeSocket("open");
      signIn.verdict = "unreachable";
      engine.refusing = true;
      await act(async () => engine.drop());
      composeSocket("reconnecting");
      await wait(21_000);
      expect(banner("Offline")).toBeInTheDocument();

      engine.refusing = false;
      const dials = engine.sockets.length;
      composeSocket("open");
      await wait(0);
      expect(banner("Offline")).not.toBeInTheDocument();
      // Atlas answers, but this chat's own socket is still on its way.
      expect(banner("Connecting")).toBeInTheDocument();
      await wait(300);
      expect(engine.sockets).toHaveLength(dials + 1);
      expect(banner("Connecting")).not.toBeInTheDocument();
      expect(statuses()).toContain("Atlas is back.");
    } finally {
      spread.mockRestore();
    }
  });

  it("what Atlas couldn't read while it was out reads again when it's back", async () => {
    vi.useFakeTimers();
    // Mid-afternoon, so the brief Atlas wrote an hour ago is today's, as Today's output shows.
    vi.setSystemTime(new Date(2026, 9, 9, 15));
    const engine = new FakeEngine();
    const documents = new FakeDocuments(
      [{ id: "brief", kind: "morning", title: "Your Friday brief" }],
      new Date(),
    );
    documents.failing = true;
    await openMainWindow({ engine, sources: documents.sources });
    await wait(0);
    // Home draws "Atlas wrote" only from documents it could read: nothing while they fail.
    expect(screen.queryByRole("region", { name: "Today" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Your Friday brief, / })).not.toBeInTheDocument();

    signIn.verdict = "unreachable";
    engine.refusing = true;
    await act(async () => engine.drop());
    await wait(21_000);
    documents.failing = false;
    signIn.verdict = "signed-in";
    engine.refusing = false;
    await wait(1_250);

    expect(statuses()).toContain("Atlas is back.");
    const written = screen.getByRole("region", { name: "Today" });
    expect(
      within(written).getByRole("button", { name: /^Your Friday brief, / }),
    ).toBeInTheDocument();
  });

  it("a short drop that answers again says nothing more", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    await openMainWindow({ engine });

    await act(async () => engine.drop());
    await wait(1_000);

    expect(banner("Reconnecting")).not.toBeInTheDocument();
    expect(statuses()).not.toContain("Atlas is back.");
  });

  // The real-app run 2026-11-10-20-45-00-20: after a long outage, "Atlas is offline." stayed up to
  // about 4 s once Atlas was back, until the next check, 10 s apart once offline.
  it("after a long time offline, Atlas back is connected within a second and a quarter, not at the next of checks far apart", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    await openMainWindow({ engine });
    signIn.verdict = "unreachable";
    engine.refusing = true;
    await act(async () => engine.drop());
    // Long enough that the socket waits a minute between dials.
    await wait(305_000);
    expect(banner("Offline")).toBeInTheDocument();

    for (const back of [0, 300, 600, 900]) {
      await wait(back);
      signIn.verdict = "signed-in";
      engine.refusing = false;
      const dials = engine.sockets.length;
      // A check within a second, and the socket's dial within 250 ms of its answer.
      await wait(1_250);

      expect(engine.sockets).toHaveLength(dials + 1);
      expect(banner("Offline")).not.toBeInTheDocument();
      expect(banner("Reconnecting")).not.toBeInTheDocument();

      // Out of reach again, long enough to be offline.
      signIn.verdict = "unreachable";
      engine.refusing = true;
      await act(async () => engine.drop());
      await wait(305_000);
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
    await wait(25_000);
    expect(banner("Offline")).toBeInTheDocument();

    windowShown(false);
    await wait(10_000);
    const asked = signIn.asked;
    await wait(60_000);
    expect(signIn.asked - asked).toBe(6);

    signIn.verdict = "signed-in";
    engine.refusing = false;
    const dials = engine.sockets.length;
    windowShown(true);
    await wait(0);
    expect(signIn.asked - asked).toBe(7);
    await wait(250);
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
    await wait(25_000);

    const asked = signIn.asked;
    await wait(10_000);
    expect(signIn.asked - asked).toBe(10);
  });

  it("when Atlas can't be reached as the window opens, it says so", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    engine.refusing = true;
    signIn.verdict = "unreachable";
    await openMainWindow({ engine });

    // R191: nothing until Atlas has been out of reach 2 s (checking from the first check, at 1 s),
    // then "Connecting to Atlas…".
    await wait(1_000);
    expect(banner("Connecting")).not.toBeInTheDocument();
    await wait(2_000);
    expect(banner("Connecting")).toBeInTheDocument();
    await wait(16_000);
    expect(banner("Offline")).not.toBeInTheDocument();
    await wait(1_000);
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
    await wait(1_000);
    expect(statuses()).toContain("Atlas is back.");
  });

  it("a computer whose sign-in the server refuses opens on Signed out", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    engine.refusing = true;
    signIn.verdict = "signed-out";
    await openMainWindow({ engine });

    await wait(1_000);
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
        "Your sales agent. It works through your mail, calendar and apps, and brings you what needs you.",
      ),
    ).toBeVisible();
    expect(
      screen.getByText(
        "Use your work account. Signing in only tells Atlas who you are; nothing is connected yet.",
      ),
    ).toBeVisible();
  });

  // 2026-11-03: the first key was black with a grey letter G. 2026-11-13: Google's key leads in
  // ink again, its own four-colour G kept; Microsoft's stays the white button under it.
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
        }),
      },
    });

    expect(await screen.findByRole("status", { name: "Atlas's health" })).toHaveTextContent(
      "Atlas lost access to your Google mail and 1 more. Reconnect it so Atlas can keep drafting replies.",
    );
  });

  // R58: a lost connection is one quiet line in the top bar's right side, its app named alone, the
  // account and the engine's words its title and description; it pushes nothing down.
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
    // Under 1100 px of window the words give way to the key and the ×, still read aloud.
    expect(words).toHaveClass("max-[1099px]:sr-only");
    expect(line).toHaveAttribute(
      "title",
      "Atlas lost access to Slack. dana@northwind.io in Northwind. Slack no longer accepts Atlas's sign-in.",
    );
    // The key names its app (R80); its title is the line's words.
    expect(within(line).getByRole("button", { name: "Reconnect Slack" })).toHaveAttribute(
      "title",
      "Atlas lost access to Slack.",
    );
    expect(within(line).getByRole("button", { name: "Dismiss" })).toBeInTheDocument();
    expect(screen.queryByRole("status", { name: "Needs you" })).toBeNull();
  });
});
