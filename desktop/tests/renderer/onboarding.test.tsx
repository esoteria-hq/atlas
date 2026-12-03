// Onboarding (old Atlas views/atlas/GrantChecklist.tsx and GrantsScreen.tsx;
// docs/adr/2026-11-05-onboarding-connects-nothing.md): Let Atlas in with this computer's
// permissions (four that hold Open Atlas, then calls and files for now or later), then Home,
// remembered, with no mail to connect first; shown too while a new Atlas is still being set up;
// and Let Atlas back in when macOS takes a permission away.
import { focusManager } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { GrantKey } from "../../src/preload/bridge";
import type { AtlasSources } from "../../src/renderer/api/sources";
import { composeKeyName, dictateKeyName } from "../../src/renderer/lib/platform";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";
import { openMainWindow, signIn, statuses } from "./open-main-window";

const heading = (name: string) => screen.findByRole("heading", { level: 1, name });
const permissions = () => screen.getByRole("list", { name: "Permissions" });
const later = () => screen.getByRole("list", { name: "Add now or later" });
const titles = (list: HTMLElement) =>
  within(list)
    .getAllByRole("listitem")
    .map((item) => item.querySelector("b")?.textContent);
const rowIn = (list: HTMLElement, name: string) =>
  within(list)
    .getAllByRole("listitem")
    .find((item) => item.textContent?.includes(name)) as HTMLElement;
const row = (name: string) => rowIn(permissions(), name);
const laterRow = (name: string) => rowIn(later(), name);

async function firstLaunch(
  options: {
    platform?: string;
    sources?: Partial<AtlasSources>;
    engine?: FakeEngine;
    glances?: boolean;
  } = {},
) {
  const computer = new FakeComputer({ onboarded: false });
  computer.glances = options.glances ?? null;
  const page = await openMainWindow({ computer, ...options });
  return { ...page, computer };
}

describe("onboarding", () => {
  it("opens on Let Atlas in with no rail, no steps and nothing to connect", async () => {
    const { openSignIn } = await firstLaunch();

    expect(await heading("Let Atlas in on this Mac.")).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "Atlas" })).not.toBeInTheDocument();
    expect(screen.queryByRole("img", { name: /^Step / })).toBeNull();
    expect(screen.queryByRole("button", { name: "Back" })).toBeNull();
    expect(screen.queryByRole("button", { name: /mail and calendar/ })).toBeNull();
    expect(screen.queryByText(/mail/i)).toBeNull();
    expect(openSignIn).not.toHaveBeenCalled();
  });

  it("Let Atlas in asks for the four that talking to Atlas needs, ticks each once allowed, and Open Atlas lands on Home for good", async () => {
    const { user, computer } = await firstLaunch();
    await heading("Let Atlas in on this Mac.");
    expect(titles(permissions())).toEqual([
      "Microphone",
      "Accessibility",
      "Input Monitoring",
      "Screen Recording",
    ]);
    expect(titles(later())).toEqual(["Your calls", "Your files"]);
    expect(
      screen.getByText(
        "Four permissions and Atlas works in every app. You can change any of them later.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open Atlas" })).toBeDisabled();
    expect(await screen.findByText("0 of 4 allowed")).toBeInTheDocument();

    await user.click(within(row("Microphone")).getByRole("button", { name: "Allow: Microphone" }));
    expect(await within(row("Microphone")).findByText("Allowed")).toBeInTheDocument();
    expect(screen.getByText("1 of 4 allowed")).toBeInTheDocument();

    // A switch macOS only lets the user turn on in System Settings stays off after its press,
    // and turns to Allowed by itself once they switch it on there.
    computer.answers.accessibility = "prompt";
    await user.click(
      within(row("Accessibility")).getByRole("button", { name: "Turn on: Accessibility" }),
    );
    computer.states.accessibility = "granted";
    await act(async () => window.dispatchEvent(new Event("focus")));
    expect(await within(row("Accessibility")).findByText("Allowed")).toBeInTheDocument();

    for (const title of ["Input Monitoring", "Screen Recording"]) {
      expect(screen.getByRole("button", { name: "Open Atlas" })).toBeDisabled();
      await user.click(within(row(title)).getByRole("button", { name: `Turn on: ${title}` }));
    }
    expect(computer.asked).toEqual([
      "mic",
      "accessibility",
      "input_monitoring",
      "screen_recording",
    ]);
    // Calls and files are still off: they never hold Open Atlas.
    expect(await screen.findByText("4 of 4 allowed")).toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: "Open Atlas" }));
    expect(await screen.findByRole("navigation", { name: "Atlas" })).toBeInTheDocument();
    expect(computer.onboarded).toBe(true);
    // It names Talk to Atlas's key, which works without the helper that fn waits on (live
    // 2026-11-03 it said "Hold fn" while fn wasn't heard yet).
    await waitFor(() =>
      expect(statuses()).toContain(
        "Welcome in. Hold ⌥Space in any app and ask about what's on your screen.",
      ),
    );
  });

  it("in a small window the page scrolls as a whole: no list shrinks and hides its own rows", async () => {
    await firstLaunch();
    await heading("Let Atlas in on this Mac.");
    const page = permissions().closest(".overflow-auto");
    expect(page).toContainElement(later());
    expect(page).toHaveClass("[&>*]:shrink-0");
  });

  // The user asked for one key a row and nothing else (2026-11-13): no sentence under a row, no
  // second key. Pressed again, the same key asks again; the row turns to Allowed by itself.
  it("a switch still off after its ask keeps its one key and says nothing more, then turns to Allowed", async () => {
    const { user, computer } = await firstLaunch();
    computer.answers.accessibility = "prompt";
    computer.answers.input_monitoring = "prompt";
    await heading("Let Atlas in on this Mac.");

    for (const name of ["Accessibility", "Input Monitoring"]) {
      await user.click(within(row(name)).getByRole("button", { name: `Turn on: ${name}` }));
      await waitFor(() =>
        expect(within(row(name)).getByRole("button", { name: `Turn on: ${name}` })).toBeEnabled(),
      );
      expect(within(row(name)).getAllByRole("button")).toHaveLength(1);
      expect(within(row(name)).getByRole("button")).toHaveTextContent("Turn on");
    }
    expect(permissions()).not.toHaveTextContent("System Settings");
    expect(permissions()).not.toHaveTextContent("Reset");

    // Pressed again, it asks again.
    await user.click(
      within(row("Accessibility")).getByRole("button", { name: "Turn on: Accessibility" }),
    );
    await waitFor(() =>
      expect(computer.asked).toEqual(["accessibility", "input_monitoring", "accessibility"]),
    );

    computer.states.accessibility = "granted";
    computer.states.input_monitoring = "granted";
    await act(async () => window.dispatchEvent(new Event("focus")));
    for (const name of ["Accessibility", "Input Monitoring"]) {
      expect(await within(row(name)).findByText("Allowed")).toBeInTheDocument();
    }
    expect(computer.grantsReopened).toBe(0);
  });

  it("a key keeps its word while macOS is asked: it never turns into Asking", async () => {
    const { user, computer } = await firstLaunch();
    await heading("Let Atlas in on this Mac.");
    let answer: () => void = () => undefined;
    vi.spyOn(window.atlas.grants, "ask").mockReturnValue(
      new Promise((done) => {
        answer = () => done("granted");
      }),
    );

    await user.click(within(row("Microphone")).getByRole("button", { name: "Allow: Microphone" }));

    expect(within(row("Microphone")).getByRole("button")).toHaveTextContent("Allow");
    expect(screen.queryByText("Asking")).toBeNull();
    computer.states.mic = "granted";
    await act(async () => answer());
    expect(await within(row("Microphone")).findByText("Allowed")).toBeInTheDocument();
  });

  it("Your calls asks for meeting audio and calls in the browser with one press", async () => {
    const { user, computer } = await firstLaunch();
    await heading("Let Atlas in on this Mac.");

    await user.click(
      await within(laterRow("Your calls")).findByRole("button", { name: "Allow: Your calls" }),
    );

    expect(computer.asked).toEqual(["meeting_audio", "browser_calls"]);
    expect(await within(laterRow("Your calls")).findByText("Allowed")).toBeInTheDocument();
  });

  it("Your calls is allowed only once both are: one still off keeps its key", async () => {
    const { computer } = await firstLaunch();
    computer.states = { ...computer.states, meeting_audio: "granted" };
    await heading("Let Atlas in on this Mac.");

    expect(
      await within(laterRow("Your calls")).findByRole("button", { name: "Allow: Your calls" }),
    ).toBeEnabled();
    expect(within(laterRow("Your calls")).queryByText("Allowed")).toBeNull();
  });

  it("Your files asks macOS for the folders, never for Full Disk Access", async () => {
    const { user, computer } = await firstLaunch();
    await heading("Let Atlas in on this Mac.");
    expect(screen.queryByText(/Full Disk Access/)).toBeNull();

    await user.click(
      within(laterRow("Your files")).getByRole("button", { name: "Allow: Your files" }),
    );

    expect(computer.asked).toEqual(["folders"]);
    expect(await within(laterRow("Your files")).findByText("Allowed")).toBeInTheDocument();
  });

  it("never holds anyone on a permission this Mac can't read", async () => {
    const computer = new FakeComputer({ onboarded: false });
    computer.allowAll();
    computer.states.accessibility = "unknown";
    await openMainWindow({ computer });

    expect(await screen.findByRole("button", { name: "Open Atlas" })).toBeEnabled();
  });

  it("on a Mac that can't record meetings, Your calls asks only for calls in the browser", async () => {
    const computer = new FakeComputer({ onboarded: false });
    computer.states.meeting_audio = "unknown";
    const { user } = await openMainWindow({ computer });
    await heading("Let Atlas in on this Mac.");

    await user.click(
      await within(laterRow("Your calls")).findByRole("button", { name: "Allow: Your calls" }),
    );

    expect(computer.asked).toEqual(["browser_calls"]);
    expect(await within(laterRow("Your calls")).findByText("Allowed")).toBeInTheDocument();
  });

  it("says what each permission is for, in a short line with the user's own keys", async () => {
    await firstLaunch();
    await heading("Let Atlas in on this Mac.");

    // fn is Dictate, which types; Talk to Atlas is the Compose key (live 2026-11-03 it said "hold fn
    // to talk to Atlas").
    expect(row("Microphone")).toHaveTextContent(
      `Hears you when you hold ${dictateKeyName()} to dictate, or hold ${composeKeyName()} to talk to Atlas.`,
    );
    expect(row("Accessibility")).toHaveTextContent(
      "Writes drafts where your cursor is, and reads the window you're using.",
    );
    expect(row("Input Monitoring")).toHaveTextContent(
      `Notices ${dictateKeyName()} in any app, not just inside Atlas.`,
    );
    expect(row("Screen Recording")).toHaveTextContent("Atlas looks at the window you're in");
    expect(laterRow("Your calls")).toHaveTextContent(
      "Records both sides of a Meet, Zoom or Teams call.",
    );
    expect(laterRow("Your files")).toHaveTextContent(
      "Desktop, Documents and Downloads. macOS asks once for each.",
    );
    expect(screen.queryByText(/fn key/)).toBeNull();
    // The long line under the list is gone: a switch still off explains itself on its own row.
    expect(screen.queryByText(/The switches are in System Settings/)).toBeNull();
  });

  it("Screen Recording is asked for Compose, and Open Atlas waits for it", async () => {
    const { user, computer } = await firstLaunch();
    computer.allowAll();
    computer.states.screen_recording = "prompt";
    computer.answers.screen_recording = "prompt";
    await heading("Let Atlas in on this Mac.");

    expect(row("Screen Recording")).toHaveTextContent(
      // P19: what the look is for, with the user's own key; it makes no claim beyond Compose.
      "When you hold ⌥Space, Atlas looks at the window you're in, so you can ask about what's on your screen.",
    );
    await user.click(
      within(row("Screen Recording")).getByRole("button", { name: "Turn on: Screen Recording" }),
    );
    expect(computer.asked).toEqual(["screen_recording"]);
    expect(await screen.findByRole("button", { name: "Open Atlas" })).toBeDisabled();
    expect(screen.getByText("3 of 4 allowed")).toBeInTheDocument();

    computer.states.screen_recording = "granted";
    await act(async () => window.dispatchEvent(new Event("focus")));
    await waitFor(() => expect(screen.getByRole("button", { name: "Open Atlas" })).toBeEnabled());
  });

  it("asks nothing about Glances, which is on already on a Mac", async () => {
    await firstLaunch({ glances: true });
    await heading("Let Atlas in on this Mac.");

    expect(screen.queryByRole("switch", { name: "Glances" })).toBeNull();
    expect(screen.queryByText(/Glances/)).toBeNull();
  });

  it("on Windows it asks only for the microphone", async () => {
    await firstLaunch({ platform: "win32" });
    await heading("Let Atlas in.");

    expect(
      screen.getByText("One permission, so Atlas can hear you. You can change it later."),
    ).toBeInTheDocument();
    expect(within(permissions()).getAllByRole("listitem")).toHaveLength(1);
    expect(screen.queryByRole("list", { name: "Add now or later" })).toBeNull();
    expect(screen.getByRole("button", { name: "Open Atlas" })).toBeDisabled();
    expect(screen.queryByRole("switch", { name: "Glances" })).toBeNull();
  });

  it("on Linux, which has no permission to ask for, opens on Home, finished for good", async () => {
    const { computer } = await firstLaunch({ platform: "linux" });

    expect(await screen.findByRole("navigation", { name: "Atlas" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /^Let Atlas in/ })).toBeNull();
    expect(computer.asked).toEqual([]);
    expect(computer.onboarded).toBe(true);
  });
});

// The permissions are this computer's alone, so the minute a just-paid Atlas takes to build is
// spent on them (docs/adr/2026-11-13-onboarding-asks-for-folders-and-requires-four.md).
describe("onboarding while a new Atlas is set up", () => {
  async function settingUp(computer: FakeComputer) {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    engine.refusing = true;
    signIn.verdict = "setting-up";
    await openMainWindow({ engine, computer });
    await act(() => vi.advanceTimersByTimeAsync(1_000));
    return async () => {
      signIn.verdict = "signed-in";
      engine.refusing = false;
      await act(() => vi.advanceTimersByTimeAsync(6_000));
      vi.useRealTimers();
    };
  }

  it("shows Let Atlas in meanwhile, saying Atlas is being set up, and stays there once it is", async () => {
    const computer = new FakeComputer({ onboarded: false });
    const atlasIsBuilt = await settingUp(computer);

    expect(
      screen.getByRole("heading", { level: 1, name: "Let Atlas in on this Mac." }),
    ).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Setting up your Atlas" })).toBeNull();
    expect(screen.getByText("Setting up your Atlas, about a minute")).toBeVisible();

    await atlasIsBuilt();

    expect(await heading("Let Atlas in on this Mac.")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.queryByText("Setting up your Atlas, about a minute")).toBeNull(),
    );
    expect(computer.onboarded).toBe(false);
  });

  it("Open Atlas before Atlas is built waits on Setting up your Atlas, then Home", async () => {
    const computer = new FakeComputer({ onboarded: false });
    computer.allowAll();
    const atlasIsBuilt = await settingUp(computer);

    fireEvent.click(screen.getByRole("button", { name: "Open Atlas" }));
    await act(() => vi.advanceTimersByTimeAsync(100));

    expect(screen.getByRole("heading", { name: "Setting up your Atlas" })).toBeVisible();
    expect(computer.onboarded).toBe(true);

    await atlasIsBuilt();

    expect(await screen.findByRole("navigation", { name: "Atlas" })).toBeInTheDocument();
  });

  it("a computer that already finished onboarding waits on Setting up your Atlas", async () => {
    const atlasIsBuilt = await settingUp(new FakeComputer());

    expect(screen.getByRole("heading", { name: "Setting up your Atlas" })).toBeVisible();

    await atlasIsBuilt();
  });
});

describe("onboarding and sign-in", () => {
  it("a computer signed out during onboarding comes back to onboarding, not Home", async () => {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    const computer = new FakeComputer({ onboarded: false });
    await openMainWindow({ engine, computer });
    signIn.verdict = "signed-out";
    engine.refusing = true;
    await act(async () => engine.drop());
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.getByRole("heading", { name: "This computer is signed out." })).toBeVisible();

    signIn.verdict = "signed-in";
    engine.refusing = false;
    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    await act(() => vi.advanceTimersByTimeAsync(1_000));

    expect(
      screen.getByRole("heading", { level: 1, name: "Let Atlas in on this Mac." }),
    ).toBeInTheDocument();
    vi.useRealTimers();
  });
});

describe("Let Atlas back in", () => {
  it("asks again for a permission macOS took away, and Not now goes Home", async () => {
    const computer = new FakeComputer();
    computer.allowAll();
    computer.states.accessibility = "prompt";
    computer.lost = ["accessibility"];
    const { user } = await openMainWindow({ computer });

    expect(await heading("Let Atlas back in.")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Your Mac turned one of Atlas's permissions off. This usually happens when Atlas updates. Turn it back on and everything works as before.",
      ),
    ).toBeInTheDocument();
    expect(within(permissions()).getAllByRole("listitem")).toHaveLength(1);

    await user.click(screen.getByRole("button", { name: "Not now" }));
    expect(await screen.findByRole("navigation", { name: "Atlas" })).toBeInTheDocument();
    // Not now lets it go; until then it stays on Let Atlas back in, launch after launch.
    expect(computer.lostLetGo).toBe(1);
  });

  it("Done, once all are back, lets nothing go: there is nothing left off", async () => {
    const computer = new FakeComputer();
    computer.allowAll();
    computer.lost = ["accessibility"];
    const { user } = await openMainWindow({ computer });

    await heading("Let Atlas back in.");
    await user.click(await screen.findByRole("button", { name: "Done" }));

    expect(await screen.findByRole("navigation", { name: "Atlas" })).toBeInTheDocument();
    expect(computer.lostLetGo).toBe(0);
  });

  it("on a later visit shows what main finds lost now, never the last visit's rows", async () => {
    const computer = new FakeComputer();
    computer.allowAll();
    computer.states.accessibility = "prompt";
    computer.lost = ["accessibility"];
    const { user } = await openMainWindow({ computer });
    await heading("Let Atlas back in.");
    await user.click(screen.getByRole("button", { name: "Not now" }));
    await screen.findByRole("navigation", { name: "Atlas" });
    let answer: (lost: GrantKey[]) => void = () => undefined;
    vi.spyOn(window.atlas.grants, "lost").mockReturnValue(
      new Promise((done) => {
        answer = done;
      }),
    );
    computer.states.input_monitoring = "prompt";

    await act(async () => computer.findLost(["input_monitoring"]));
    await heading("Let Atlas back in.");

    expect(screen.queryByRole("list", { name: "Permissions" })).toBeNull();
    await act(async () => answer(["input_monitoring"]));
    const shown = await screen.findByRole("list", { name: "Permissions" });
    expect(within(shown).getAllByRole("listitem")).toHaveLength(1);
    expect(row("Input Monitoring")).toBeDefined();
  });

  it("keeps a row the user turned back on, ticked, when the window is focused again", async () => {
    const computer = new FakeComputer();
    computer.allowAll();
    computer.states.accessibility = "prompt";
    computer.lost = ["accessibility"];
    await openMainWindow({ computer });
    await heading("Let Atlas back in.");
    const read = vi.spyOn(window.atlas.grants, "lost");

    // The user turns it back on in System Settings, which main no longer counts as lost, and
    // comes back to the window.
    computer.states.accessibility = "granted";
    computer.lost = [];
    await act(async () => {
      focusManager.setFocused(false);
      focusManager.setFocused(true);
      fireEvent.focus(window);
    });

    expect(await within(row("Accessibility")).findByText("Allowed")).toBeInTheDocument();
    expect(read).not.toHaveBeenCalled();
    expect(within(permissions()).getAllByRole("listitem")).toHaveLength(1);
  });

  it("opens when main finds a permission gone while Atlas runs", async () => {
    const computer = new FakeComputer();
    computer.allowAll();
    await openMainWindow({ computer });
    computer.states.input_monitoring = "prompt";

    await act(async () => computer.findLost(["input_monitoring"]));

    expect(await heading("Let Atlas back in.")).toBeInTheDocument();
    expect(row("Input Monitoring")).toHaveTextContent(
      `Notices ${dictateKeyName()} in any app, not just inside Atlas.`,
    );
  });
});
