// A first launch on a Mac that can run Atlas itself
// (docs/adr/2026-12-05-welcome-has-one-key-and-onboarding-offers-the-mail.md), and a plan named by
// the account its program is signed in to, or signed in to one for Atlas alone
// (docs/adr/2026-12-07-atlas-names-the-account-its-plan-runs-on.md).
import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { RpcMethods } from "../../src/contract/generated";
import type { ServerConnection } from "../../src/preload/bridge";
import type { SetUp } from "../../src/shared/self-hosting";
import { eventually } from "./eventually";
import { FakeEngine } from "./fake-engine";
import { brought } from "../../src/renderer/lib/scroll-into-view";
import { FakeComputer } from "./fake-grants";
import { FakeSelfHosting } from "./fake-self-hosting";
import { main, openMainWindow, signIn, statuses } from "./open-main-window";

const heading = (name: string) => screen.findByRole("heading", { level: 1, name });

async function welcome({ platform = "darwin", fake = new FakeSelfHosting() } = {}) {
  const page = await openMainWindow({
    server: null,
    platform,
    bridge: { selfHosting: fake.bridge },
  });
  const reopen = vi.fn(async () => undefined);
  window.atlas.signIn = { ...window.atlas.signIn, reopen };
  await heading("Welcome to Atlas");
  return { ...page, fake, reopen };
}

const SELF_HOSTED: ServerConnection = {
  serverUrl: "http://127.0.0.1:8700",
  token: "engine-token",
  selfHosted: true,
};

async function openedOnThisMac(fake = new FakeSelfHosting(), platform = "darwin") {
  const engine = new FakeEngine();
  engine.modelKey.noKeyFile();
  const computer = new FakeComputer({ onboarded: false });
  const page = await openMainWindow({
    server: SELF_HOSTED,
    engine,
    computer,
    platform,
    bridge: { selfHosting: fake.bridge },
  });
  await heading("Choose your AI");
  return { ...page, fake, engine, computer };
}

const tell = (fake: FakeSelfHosting, state: SetUp) =>
  act(async () => {
    fake.says(state);
    await new Promise((resolve) => setTimeout(resolve, 0));
  });

const rowOf = (name: string) => screen.getByRole("listitem", { name });
const uses = (engine: FakeEngine) =>
  engine.requests.flatMap((request) =>
    request.method === "model_key.use_subscription"
      ? [request.params as RpcMethods["model_key.use_subscription"]["params"]]
      : [],
  );
const checklist = () =>
  within(screen.getByRole("list", { name: "Setting up" }))
    .getAllByRole("listitem")
    .map(
      (item) => `${item.getAttribute("aria-current") === "step" ? "> " : ""}${item.textContent}`,
    );

describe("Welcome on a Mac that can run Atlas itself", () => {
  it("has one key, Get started, focused, which starts setup with no sign-in", async () => {
    const { user, fake, reopen } = await welcome();
    const start = screen.getByRole("button", { name: "Get started" });

    expect(start).toHaveFocus();
    expect(
      screen.getByText(
        "Your AI agent. It runs on your Mac, works through your mail, calendar and apps, and brings you what needs you.",
      ),
    ).toBeVisible();
    expect(screen.getByText("Free. Uses your Claude or ChatGPT plan, or an AI key.")).toBeVisible();
    expect(screen.getAllByRole("button").map((key) => key.textContent)).toEqual([
      "Get started",
      "Sign in to Atlas Cloud",
      "Connect to another computer",
    ]);
    expect(screen.queryByRole("button", { name: /Continue with/ })).toBeNull();
    expect(fake.runs).toBe(0);

    await user.keyboard("{Enter}");

    expect(await heading("Setting up Atlas on this Mac")).toBeVisible();
    expect(fake.runs).toBe(1);
    expect(reopen).not.toHaveBeenCalled();
  });

  it("offers Sign in to Atlas Cloud with Google and Microsoft sign-in and a Back button", async () => {
    const { user, reopen } = await welcome();
    const start = vi.fn(async () => "signed-in" as const);
    window.atlas.signIn = { ...window.atlas.signIn, start };

    await user.click(screen.getByRole("button", { name: "Sign in to Atlas Cloud" }));
    expect(await heading("Sign in to Atlas Cloud")).toBeVisible();
    expect(screen.getByRole("button", { name: /Continue with Google/ })).toBeVisible();
    expect(screen.getByRole("button", { name: /Continue with Microsoft/ })).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Back" }));
    expect(await heading("Welcome to Atlas")).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Sign in to Atlas Cloud" }));
    await user.click(screen.getByRole("button", { name: /Continue with Google/ }));
    expect(start).toHaveBeenCalledWith("google");
    await eventually(() => expect(reopen).toHaveBeenCalledTimes(1));
  });

  it("on Windows, says it runs on your PC, and Get started sets Atlas up on this PC", async () => {
    const { user, fake, reopen } = await welcome({ platform: "win32" });

    expect(screen.getByRole("button", { name: "Get started" })).toHaveFocus();
    expect(
      screen.getByText(
        "Your AI agent. It runs on your PC, works through your mail, calendar and apps, and brings you what needs you.",
      ),
    ).toBeVisible();
    expect(screen.queryByRole("button", { name: /Continue with/ })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Get started" }));

    expect(await heading("Setting up Atlas on this PC")).toBeVisible();
    expect(fake.runs).toBe(1);
    expect(reopen).not.toHaveBeenCalled();
    expect(checklist()).toEqual([
      "> Getting what Atlas runs on",
      "Getting Atlas",
      "Starting Atlas",
      "Keeping it running when your PC starts",
    ]);
    expect(
      screen.getByText(
        "Atlas lives in your home folder. Nothing you do in Atlas leaves this PC except to the apps and AI you connect.",
      ),
    ).toBeVisible();
  });

  it.each([
    [3, "This computer is missing a program Atlas needs, so nothing was installed."],
    [4, "Atlas can't run on this PC, so nothing was installed."],
    [5, "Atlas is already being set up on this PC. Try again in a minute."],
    [6, "Atlas couldn't download its code. Check you're online, then Try again."],
    [8, "Atlas was set up but didn't start. Try again."],
  ])("on Windows, a failure with exit code %s says so plainly", async (code, says) => {
    const { user, fake } = await welcome({ platform: "win32" });
    await user.click(screen.getByRole("button", { name: "Get started" }));

    await tell(fake, { phase: "failed", code });

    expect(screen.getByRole("alert")).toHaveTextContent(says);
    expect(screen.queryByRole("button", { name: "Get Apple's tools" })).toBeNull();
  });
});

describe("Setting up Atlas on a PC it can't run on", () => {
  it.each([
    [
      "administrator",
      "Atlas can't set itself up with administrator rights. If you opened Atlas with Run as administrator, close it and open it the usual way, then Try again.",
    ],
    [
      "windows-10-on-arm",
      "Atlas needs Windows 11 on a PC with an ARM processor. Update this PC to Windows 11, then Try again.",
    ],
    [
      "not-64-bit",
      "Atlas needs 64-bit Windows, and this PC runs 32-bit Windows, so Atlas can't run on it.",
    ],
    [
      "old-powershell",
      "Atlas needs Windows PowerShell 5.1, which comes with Windows 10 and 11. Update Windows, then Try again.",
    ],
    [
      "no-user-folder",
      "Windows didn't tell Atlas where your user folder is, so nothing was installed. Restart your PC, then Try again.",
    ],
  ] as const)("says why for %s", async (reason, says) => {
    const { user, fake } = await welcome({ platform: "win32" });
    await user.click(screen.getByRole("button", { name: "Get started" }));

    await tell(fake, { phase: "failed", code: 4, reason });

    expect(screen.getByRole("alert")).toHaveTextContent(says);
    expect(screen.getByRole("button", { name: "Try again" })).toBeVisible();
  });

  it.each(["darwin", "linux"] as const)(
    "on %s, an exit 4 keeps its words, whatever the reason",
    async (platform) => {
      const { user, fake } = await welcome({ platform });
      await user.click(screen.getByRole("button", { name: "Get started" }));

      await tell(fake, { phase: "failed", code: 4, reason: "administrator" });

      expect(screen.getByRole("alert")).toHaveTextContent(
        "Atlas couldn't finish setting up. Try again.",
      );
    },
  );
});

describe("Setting up Atlas on this Mac", () => {
  it("runs the installer and shows its steps as the checklist, then Next opens Atlas again", async () => {
    const { user, fake, reopen } = await welcome();
    await user.click(screen.getByRole("button", { name: "Get started" }));

    expect(await heading("Setting up Atlas on this Mac")).toBeVisible();
    expect(fake.runs).toBe(1);
    expect(screen.getByText("A few minutes, once. You can leave this open.")).toBeVisible();
    expect(checklist()).toEqual([
      "> Getting what Atlas runs on",
      "Getting Atlas",
      "Starting Atlas",
      "Keeping it running when your Mac starts",
    ]);

    await tell(fake, { phase: "running", step: "code" });
    await tell(fake, { phase: "running", step: "packages" });
    expect(checklist()).toEqual([
      "Getting what Atlas runs on, done",
      "> Getting Atlas",
      "Starting Atlas",
      "Keeping it running when your Mac starts",
    ]);
    expect(screen.queryByRole("button", { name: "Next" })).toBeNull();

    await tell(fake, { phase: "running", step: "chrome" });
    expect(checklist()[2]).toBe("> Starting Atlas");
    await tell(fake, { phase: "running", step: "service" });
    expect(checklist()[3]).toBe("> Keeping it running when your Mac starts");
    await tell(fake, { phase: "done" });
    expect(checklist().every((row) => row.endsWith(", done"))).toBe(true);

    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(reopen).toHaveBeenCalledTimes(1);
  });

  it("the row that is downloading says how much it has downloaded so far, until the next step", async () => {
    const { user, fake } = await welcome();
    await user.click(screen.getByRole("button", { name: "Get started" }));
    await tell(fake, { phase: "running", step: "packages" });
    expect(checklist()[1]).toBe("> Getting Atlas");

    await tell(fake, { phase: "running", step: "packages", downloaded: 17 });
    expect(checklist()[1]).toBe("> Getting Atlas, 17 MB downloaded");
    await tell(fake, { phase: "running", step: "packages", downloaded: 142 });
    expect(checklist()[1]).toBe("> Getting Atlas, 142 MB downloaded");

    await tell(fake, { phase: "running", step: "profile" });
    expect(checklist()).toEqual([
      "Getting what Atlas runs on, done",
      "Getting Atlas, done",
      "> Starting Atlas",
      "Keeping it running when your Mac starts",
    ]);
  });

  it.each([
    [5, "Atlas is already being set up on this Mac. Try again in a minute."],
    [6, "Atlas couldn't download its code. Check you're online, then Try again."],
    [7, "Atlas couldn't download what it runs on. Check you're online, then Try again."],
    [8, "Atlas was set up but didn't start. Try again."],
    [1, "Atlas couldn't finish setting up. Try again."],
    [4, "Atlas couldn't finish setting up. Try again."],
    [null, "Atlas couldn't finish setting up. Try again."],
  ])(
    "a failure with exit code %s says so plainly, and Try again runs it again",
    async (code, says) => {
      const { user, fake } = await welcome();
      await user.click(screen.getByRole("button", { name: "Get started" }));
      await tell(fake, { phase: "running", step: "packages" });

      await tell(fake, { phase: "failed", code });

      expect(screen.getByRole("alert")).toHaveTextContent(says);
      expect(screen.queryByRole("list", { name: "Setting up" })).toBeNull();
      expect(screen.queryByRole("button", { name: "Get Apple's tools" })).toBeNull();
      await user.click(screen.getByRole("button", { name: "Try again" }));
      expect(fake.runs).toBe(2);
      expect(screen.queryByRole("alert")).toBeNull();
      expect(checklist()[0]).toBe("> Getting what Atlas runs on");
    },
  );

  it("an app that doesn't say its build says Atlas can't be set up from it", async () => {
    const { user, fake } = await welcome();
    await user.click(screen.getByRole("button", { name: "Get started" }));

    await tell(fake, { phase: "failed", code: null, unstamped: true });

    expect(screen.getByRole("alert")).toHaveTextContent(
      "This copy of the Atlas app doesn't say which version of Atlas it was built with, so nothing was installed. Download the Atlas app again, then open it.",
    );
  });

  it("reaching the engine it just set up says nothing of Atlas being back, and stays put", async () => {
    vi.useFakeTimers();
    const fake = new FakeSelfHosting();
    const page = await openMainWindow({
      server: null,
      platform: "darwin",
      bridge: { selfHosting: fake.bridge },
    });
    await act(() => vi.advanceTimersByTimeAsync(0));
    fireEvent.click(screen.getByRole("button", { name: "Get started" }));
    await act(() => vi.advanceTimersByTimeAsync(0));

    window.atlas.connection = async () => SELF_HOSTED;
    signIn.verdict = "signed-in";
    act(() => fake.says({ phase: "done" }));
    const said = new Set<string>();
    for (let second = 0; second < 65; second += 1) {
      await act(() => vi.advanceTimersByTimeAsync(1_000));
      for (const status of statuses()) said.add(status);
    }

    expect(page.engine.sockets.length).toBeGreaterThan(0);
    expect(main.atlasReach.reach).toBe("open");
    expect(screen.getByRole("heading", { name: "Setting up Atlas on this Mac" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Next" })).toBeVisible();
    expect([...said]).not.toContain("Atlas is back.");
  });

  it("Atlas set up but unable to browse says why and the command that fixes it, with Try again beside Next", async () => {
    const { user, fake, reopen } = await welcome({ platform: "linux" });
    await user.click(screen.getByRole("button", { name: "Get started" }));
    const command =
      "cd /tmp && curl -fLO https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb && sudo apt update && sudo apt install -y ./google-chrome-stable_current_amd64.deb";

    await tell(fake, {
      phase: "done",
      browser: { says: "Atlas can't browse the web yet: install Google Chrome.", command },
    });

    const note = screen.getByRole("region", { name: "Atlas can't browse yet" });
    expect(note).toHaveTextContent("Atlas can't browse the web yet: install Google Chrome.");
    expect(within(note).getByText(command)).toBeVisible();
    await user.click(within(note).getByRole("button", { name: "Copy" }));
    expect(await navigator.clipboard.readText()).toBe(command);
    expect(note).toHaveTextContent("Then Try again, and Atlas uses it.");
    await user.click(within(note).getByRole("button", { name: "Try again" }));
    expect(fake.runs).toBe(2);
    expect(screen.queryByRole("region", { name: "Atlas can't browse yet" })).toBeNull();

    await tell(fake, { phase: "done" });
    expect(screen.queryByRole("region", { name: "Atlas can't browse yet" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(reopen).toHaveBeenCalledTimes(1);
  });

  it("Atlas set up but its Chrome didn't start, with nothing to run, offers Try again and Next", async () => {
    const { user, fake } = await welcome();
    await user.click(screen.getByRole("button", { name: "Get started" }));

    await tell(fake, {
      phase: "done",
      browser: {
        says: "Atlas's Chrome didn't start, so Atlas can't browse the web yet.",
        command: null,
      },
    });

    const note = screen.getByRole("region", { name: "Atlas can't browse yet" });
    expect(note).toHaveTextContent(
      "Atlas's Chrome didn't start, so Atlas can't browse the web yet.",
    );
    expect(within(note).queryByRole("button", { name: "Copy" })).toBeNull();
    expect(within(note).getByRole("button", { name: "Try again" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Next" })).toBeVisible();
  });

  it("a Mac without Apple's command line tools asks macOS for them", async () => {
    const { user, fake } = await welcome();
    await user.click(screen.getByRole("button", { name: "Get started" }));

    await tell(fake, { phase: "failed", code: 3 });

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Atlas needs Apple's command line tools, which this Mac doesn't have yet. Get them, and once macOS has installed them, Try again.",
    );
    await user.click(screen.getByRole("button", { name: "Get Apple's tools" }));
    expect(fake.appleTools).toBe(1);
  });
});

describe("a first launch on Linux", () => {
  it("Welcome and Setting up say this computer, its failures too", async () => {
    const { user, fake } = await welcome({ platform: "linux" });
    expect(
      screen.getByText(
        "Your AI agent. It runs on this computer, works through your mail, calendar and apps, and brings you what needs you.",
      ),
    ).toBeVisible();
    expect(screen.queryByRole("button", { name: /Continue with/ })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Get started" }));

    expect(await heading("Setting up Atlas on this computer")).toBeVisible();
    expect(checklist()[3]).toBe("Keeping it running when your computer starts");
    expect(
      screen.getByText(
        "Atlas lives in your home folder. Nothing you do in Atlas leaves this computer except to the apps and AI you connect.",
      ),
    ).toBeVisible();
    await tell(fake, { phase: "failed", code: 5 });
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Atlas is already being set up on this computer. Try again in a minute.",
    );
    expect(document.body.textContent).not.toMatch(/Mac/);
  });

  it("Which AI says what's on this computer, and a chosen AI opens Home, as Linux asks for no permission", async () => {
    const fake = new FakeSelfHosting();
    fake.plans.chatgpt = "missing";
    const { user, computer } = await openedOnThisMac(fake, "linux");

    expect(
      await within(rowOf("Claude")).findByText(
        "Claude Max 20x on dana@example.com, through Claude Code on this computer.",
      ),
    ).toBeVisible();
    expect(
      await within(rowOf("ChatGPT")).findByText(
        "Codex isn't on this computer yet. Atlas installs it for you.",
      ),
    ).toBeVisible();
    expect(document.body.textContent).not.toMatch(/Mac/);

    await user.click(within(rowOf("Claude")).getByRole("button", { name: "Continue" }));
    await user.click(
      within(rowOf("Claude")).getByRole("button", { name: "I understand, use Claude" }),
    );
    expect(await screen.findByRole("navigation", { name: "Atlas" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /^Let Atlas in/ })).toBeNull();
    expect(computer.onboarded).toBe(true);
    await eventually(() => expect(statuses()).toContain("Welcome in. Ask Atlas anything here."));
  });
});

describe("Which AI on Windows, with the engine on this PC (WSL or Docker)", () => {
  it("names this PC, never a Mac", async () => {
    await openedOnThisMac(new FakeSelfHosting(), "win32");

    expect(
      await within(rowOf("Claude")).findByText(
        "Claude Max 20x on dana@example.com, through Claude Code on this PC.",
      ),
    ).toBeVisible();
    expect(
      within(rowOf("Local model")).getByText(
        "Ollama, LM Studio, llama.cpp, or vLLM on this PC or your network.",
      ),
    ).toBeVisible();
    expect(document.body.textContent).not.toMatch(/Mac/);
  });
});

describe("Choose your AI", () => {
  it("comes first in onboarding on a Self-hosted Atlas with no AI, each plan saying what's on this Mac", async () => {
    const fake = new FakeSelfHosting();
    fake.plans.chatgpt = "missing";
    await openedOnThisMac(fake);

    expect(await heading("Choose your AI")).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Let Atlas in on this Mac." })).toBeNull();
    expect(
      await within(rowOf("Claude")).findByText(
        "Claude Max 20x on dana@example.com, through Claude Code on this Mac.",
      ),
    ).toBeVisible();
    expect(
      await within(rowOf("ChatGPT")).findByText(
        "Codex isn't on this Mac yet. Atlas installs it for you.",
      ),
    ).toBeVisible();
    expect(
      within(rowOf("API key")).getByText("OpenAI, Anthropic, OpenRouter, DeepSeek, Kimi or Gemini"),
    ).toBeVisible();
    expect(rowOf("API key")).not.toHaveTextContent("Your model server");
    expect(
      within(rowOf("Local model")).getByText(
        "Ollama, LM Studio, llama.cpp, or vLLM on this Mac or your network.",
      ),
    ).toBeVisible();
    expect(screen.getByText("You can switch any time in Settings › Models.")).toBeVisible();
  });

  it("on a PC offers both plans, and Connect installs the plan's program on this PC", async () => {
    const fake = new FakeSelfHosting();
    fake.plans.claude = "missing";
    fake.plans.chatgpt = "signed-out";
    const { user } = await openedOnThisMac(fake, "win32");

    expect(
      await within(rowOf("Claude")).findByText(
        "Claude Code isn't on this PC yet. Atlas installs it for you.",
      ),
    ).toBeVisible();
    expect(
      await within(rowOf("ChatGPT")).findByText(
        "Codex is on this PC but not signed in to your plan.",
      ),
    ).toBeVisible();

    await user.click(within(rowOf("Claude")).getByRole("button", { name: "Connect" }));

    expect(await heading("Setting up your Claude plan")).toBeVisible();
    expect(screen.getByText("Installing Claude Code…")).toBeVisible();
    expect(fake.isInstalling("claude")).toBe(true);
  });

  it("Continue on a signed-in plan runs Atlas on it, and onboarding goes on to Let Atlas in", async () => {
    const { user, engine } = await openedOnThisMac();

    await user.click(
      await within(rowOf("Claude")).findByRole("button", {
        name: "Continue",
      }),
    );
    await user.click(
      within(rowOf("Claude")).getByRole("button", { name: "I understand, use Claude" }),
    );

    expect(await heading("Let Atlas in on this Mac.")).toBeVisible();
    expect(engine.modelKey.view.use).toBe("claude-subscription");
    expect(uses(engine)).toEqual([{ name: "claude", sign_in: "program" }]);
  });

  it("Use a different account signs Claude Code in for Atlas alone, its own sign-in left as it was", async () => {
    const { user, fake, engine } = await openedOnThisMac();

    await user.click(await within(rowOf("Claude")).findByRole("button", { name: "Configure" }));
    await user.click(
      await within(rowOf("Claude")).findByRole("button", {
        name: "Use a different account",
      }),
    );

    expect(await heading("Setting up your Claude plan")).toBeVisible();
    expect(
      screen.getByText(
        "Atlas reaches your Claude plan through Claude Code, Claude's own app. Atlas never sees your password. The account you sign in to now is for Atlas alone: Claude Code in your terminal stays signed in as it is.",
      ),
    ).toBeVisible();
    expect(await screen.findByText("Finish in the browser window that opened.")).toBeVisible();
    expect(fake.signIns).toEqual([["claude", "atlas"]]);
    const use = screen.getByRole("button", { name: "Use my Claude plan" });
    expect(use).toBeDisabled();

    engine.modelKey.claudeForAtlas = { email: "sam@example.com", plan: "Claude Pro" };
    await act(async () => fake.signInEnds("claude"));
    expect(await screen.findByText("Claude Pro on sam@example.com")).toBeVisible();
    expect(use).toBeEnabled();
    await user.click(use);

    expect(await heading("Let Atlas in on this Mac.")).toBeVisible();
    expect(uses(engine)).toEqual([{ name: "claude", sign_in: "atlas" }]);
    expect(fake.plans.claude).toBe("signed-in");
  });

  it("a sign-in for Atlas alone that didn't finish says so, and Try again starts it again", async () => {
    const { user, fake } = await openedOnThisMac();
    await user.click(await within(rowOf("Claude")).findByRole("button", { name: "Configure" }));
    await user.click(
      await within(rowOf("Claude")).findByRole("button", {
        name: "Use a different account",
      }),
    );

    await act(async () => fake.signInEnds("claude"));

    expect(await screen.findByText("The sign-in didn't finish.")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(fake.signIns).toEqual([
      ["claude", "atlas"],
      ["claude", "atlas"],
    ]);
  });

  it("a plan the engine won't take says why, in its words", async () => {
    const { user, engine } = await openedOnThisMac();
    engine.modelKey.claude = "signed-out";

    await user.click(
      await within(rowOf("Claude")).findByRole("button", {
        name: "Continue",
      }),
    );
    await user.click(
      within(rowOf("Claude")).getByRole("button", { name: "I understand, use Claude" }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent("Claude Code isn't signed in.");
    expect(screen.getByRole("heading", { name: "Choose your AI" })).toBeVisible();
  });

  it("Add key opens the key form inline, and a saved key goes on", async () => {
    const { user, engine } = await openedOnThisMac();
    engine.modelKey.takes.add("sk-the-users-own-key-1234");

    await user.click(await screen.findByRole("button", { name: "Add key" }));
    expect(screen.getByRole("combobox", { name: "Model" })).toHaveValue("gpt-6-luna");
    await user.type(screen.getByLabelText("OpenAI key"), "sk-the-users-own-key-1234");
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(await heading("Let Atlas in on this Mac.")).toBeVisible();
    expect(engine.modelKey.view.use).toBe("own-key");
  });

  it("Connect on Local model opens the key form on it, and a saved model server goes on", async () => {
    const { user, engine } = await openedOnThisMac();
    engine.modelKey.servers.set("http://localhost:11434", ["qwen3:4b"]);

    await user.click(within(rowOf("Local model")).getByRole("button", { name: "Connect" }));
    expect(screen.getByRole("combobox", { name: "Provider" })).toHaveDisplayValue("My own model");
    await user.type(screen.getByRole("textbox", { name: "Address" }), "http://localhost:11434");
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(await heading("Let Atlas in on this Mac.")).toBeVisible();
    expect(engine.modelKey.view.provider).toBe("model-server");
  });

  it("Add key after Connect on Local model goes back to the first provider", async () => {
    const { user } = await openedOnThisMac();

    await user.click(within(rowOf("Local model")).getByRole("button", { name: "Connect" }));
    await user.click(screen.getByRole("button", { name: "Add key" }));

    expect(screen.getByRole("combobox", { name: "Provider" })).toHaveDisplayValue("OpenAI");
    expect(screen.queryByRole("textbox", { name: "Address" })).toBeNull();
  });

  it("Add key brings its form into view, Save included, with the cursor in Provider", async () => {
    const { user } = await openedOnThisMac();
    const asked: { element: HTMLElement; smooth: boolean }[] = [];
    brought.watch = (element, smooth) => asked.push({ element, smooth });
    try {
      await user.click(await screen.findByRole("button", { name: "Add key" }));

      expect(asked).toHaveLength(1);
      expect(asked[0]?.element).toContainElement(screen.getByRole("button", { name: "Save" }));
      expect(screen.getByRole("combobox", { name: "Provider" })).toHaveFocus();
    } finally {
      brought.watch = null;
    }
  });
});

describe("Setting up your ChatGPT plan", () => {
  it("installs a missing Codex, opens its sign-in, and Use my ChatGPT plan waits for it", async () => {
    const { user, fake, engine } = await openedOnThisMac();

    await user.click(
      await within(rowOf("ChatGPT")).findByRole("button", {
        name: "Connect",
      }),
    );

    expect(await heading("Setting up your ChatGPT plan")).toBeVisible();
    expect(
      screen.getByText(
        "Atlas reaches your ChatGPT plan through Codex, ChatGPT's own app. Atlas never sees your password.",
      ),
    ).toBeVisible();
    expect(screen.getByText("Installing Codex…")).toBeVisible();
    const use = screen.getByRole("button", { name: "Use my ChatGPT plan" });
    expect(use).toBeDisabled();
    expect(fake.isInstalling("chatgpt")).toBe(true);

    await act(async () => fake.installed("chatgpt"));
    expect(screen.getByText("Codex installed")).toBeVisible();
    expect(await screen.findByText("Finish in the browser window that opened.")).toBeVisible();
    expect(fake.isSigningIn("chatgpt")).toBe(true);
    await user.click(screen.getByRole("button", { name: "Open again" }));
    expect(fake.openedAgain).toEqual(["chatgpt"]);
    expect(use).toBeDisabled();

    await act(async () => fake.signInEnds("chatgpt"));
    expect(await screen.findByText("Signed in with ChatGPT")).toBeVisible();
    expect(use).toBeEnabled();
    await user.click(use);

    expect(await heading("Let Atlas in on this Mac.")).toBeVisible();
    expect(engine.modelKey.view.use).toBe("chatgpt-subscription");
  });

  it("an install that fails says so with Try again; Back stops a sign-in and returns", async () => {
    const { user, fake } = await openedOnThisMac();
    await user.click(
      await within(rowOf("ChatGPT")).findByRole("button", {
        name: "Connect",
      }),
    );

    await act(async () => fake.installed("chatgpt", "failed"));
    expect(await screen.findByText("Atlas couldn't install Codex.")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await act(async () => fake.installed("chatgpt"));
    expect(await screen.findByText("Finish in the browser window that opened.")).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Back" }));
    expect(fake.cancelled).toEqual(["chatgpt"]);
    expect(await heading("Choose your AI")).toBeVisible();
    expect(
      await within(rowOf("ChatGPT")).findByText(
        "Codex is on this Mac but not signed in to your plan.",
      ),
    ).toBeVisible();
  });

  it("an install that ends after Back stays unshown", async () => {
    const { user, fake } = await openedOnThisMac();
    await user.click(
      await within(rowOf("ChatGPT")).findByRole("button", {
        name: "Connect",
      }),
    );
    expect(await screen.findByText("Installing Codex…")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Back" }));
    expect(await heading("Choose your AI")).toBeVisible();

    await act(async () => fake.installed("chatgpt"));

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Choose your AI");
    expect(fake.isSigningIn("chatgpt")).toBe(false);
  });

  it("Back, then Connect again while the install still runs, opens one sign-in, from the new set-up", async () => {
    const { user, fake } = await openedOnThisMac();
    const setUp = async () =>
      user.click(await within(rowOf("ChatGPT")).findByRole("button", { name: "Connect" }));
    await setUp();
    expect(await screen.findByText("Installing Codex…")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Back" }));
    expect(await heading("Choose your AI")).toBeVisible();
    await setUp();
    expect(await screen.findByText("Installing Codex…")).toBeVisible();

    await act(async () => fake.installed("chatgpt"));

    expect(await screen.findByText("Finish in the browser window that opened.")).toBeVisible();
    expect(fake.signIns).toEqual([["chatgpt", "program"]]);
  });
});

describe("the whole first launch", () => {
  it("skip, this Mac, a failure and Try again, done, then the AI, a plan set up, and Let Atlas in", async () => {
    const fake = new FakeSelfHosting();
    fake.plans.claude = "missing";
    const { user, reopen } = await welcome({ fake });

    await user.click(screen.getByRole("button", { name: "Get started" }));
    await tell(fake, { phase: "running", step: "code" });
    await tell(fake, { phase: "failed", code: 6 });
    expect(screen.getByRole("alert")).toHaveTextContent("Atlas couldn't download its code.");
    await user.click(screen.getByRole("button", { name: "Try again" }));
    for (const step of ["uv", "code", "packages", "profile", "service"])
      await tell(fake, { phase: "running", step });
    await tell(fake, { phase: "done" });
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(reopen).toHaveBeenCalledTimes(1);

    cleanup();
    const { engine } = await openedOnThisMac(fake);
    expect(await heading("Choose your AI")).toBeVisible();
    await user.click(
      await within(rowOf("Claude")).findByRole("button", {
        name: "Connect",
      }),
    );
    expect(await heading("Setting up your Claude plan")).toBeVisible();
    await act(async () => fake.installed("claude"));
    await act(async () => fake.signInEnds("claude"));
    await user.click(await screen.findByRole("button", { name: "Use my Claude plan" }));

    expect(await heading("Let Atlas in on this Mac.")).toBeVisible();
    expect(engine.modelKey.view.use).toBe("claude-subscription");
  });
});
