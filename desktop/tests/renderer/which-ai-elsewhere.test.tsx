// Which AI should Atlas use? while the app uses Atlas on another computer
// (docs/adr/2026-12-05-a-plan-for-atlas-on-another-computer-is-set-up-there.md): each plan's row
// says what its engine finds on that computer, never what is on this one, and Set it up shows the
// commands to run there, installs and starts nothing here, and takes a Claude sign-in token.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { AtlasBridge, ServerConnection } from "../../src/preload/bridge";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { programsQuery } from "../../src/renderer/api/model-key";
import { ChooseAi } from "../../src/renderer/app/first-launch/ChooseAi";
import type { EngineClient } from "../../src/shared/engine-client";
import type { AtlasPlace } from "../../src/shared/where-atlas-runs";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";
import { FakeSelfHosting } from "./fake-self-hosting";
import { openMainWindow } from "./open-main-window";

const TOKEN = "sk-ant-oat01-the-users-own-setup-token";

const ELSEWHERE: ServerConnection = {
  serverUrl: "http://100.64.0.9:8700",
  token: "engine-token",
  selfHosted: true,
};

const MAC_MINI: AtlasPlace = {
  on: "another-computer",
  address: "http://100.64.0.9:8700",
  computer: "Mac mini",
  thisComputerToo: false,
};

const heading = (name: string) => screen.findByRole("heading", { level: 1, name });
const rowOf = (name: string) => screen.getByRole("listitem", { name });
const stepOf = (name: string) => screen.getByRole("listitem", { name });

/** The app opened on Atlas on the Mac mini, which has no AI yet and Claude Code there as `claude`
 * says; on this computer both plans' programs are installed and signed in. */
async function openedElsewhere(claude: "missing" | "signed-out" | "signed-in" = "missing") {
  const here = new FakeSelfHosting();
  here.plans.claude = "signed-in";
  here.plans.chatgpt = "signed-in";
  const engine = new FakeEngine();
  engine.modelKey.noKeyFile();
  engine.modelKey.claude = claude;
  engine.modelKey.codex = "signed-out";
  const where = {
    place: vi.fn(async () => MAC_MINI),
    connect: vi.fn(async () => ({ ok: true }) as const),
    switchToThisComputer: vi.fn(async () => "none-here" as const),
  } satisfies NonNullable<AtlasBridge["whereAtlasRuns"]>;
  const page = await openMainWindow({
    server: ELSEWHERE,
    engine,
    computer: new FakeComputer({ onboarded: false }),
    platform: "darwin",
    bridge: { selfHosting: here.bridge, whereAtlasRuns: where },
  });
  await heading("Which AI should Atlas use?");
  return { ...page, here, engine };
}

describe("Which AI with Atlas on another computer", () => {
  it("names the account that computer's Claude Code is signed in to, and signs in nothing here", async () => {
    await openedElsewhere("signed-in");

    expect(
      await within(rowOf("My Claude plan")).findByText(
        "Claude Max 20x on dana@example.com, through Claude Code on Mac mini.",
      ),
    ).toBeVisible();
    expect(screen.queryByRole("button", { name: "Use a different account" })).toBeNull();
  });

  it("says what is on that computer, as its engine finds it, not what is on this one", async () => {
    await openedElsewhere();

    expect(
      await within(rowOf("My Claude plan")).findByText(
        "Claude Code isn't on Mac mini yet. Set it up to see how to install it there.",
      ),
    ).toBeVisible();
    expect(
      within(rowOf("My ChatGPT plan")).getByText(
        "Codex is on Mac mini but not signed in to your plan.",
      ),
    ).toBeVisible();
  });

  it("sets Claude up with the commands to run there, and a pasted token runs Atlas on the plan", async () => {
    const { user, here, engine } = await openedElsewhere();
    engine.modelKey.takesTokens.add(TOKEN);

    await user.click(
      await within(rowOf("My Claude plan")).findByRole("button", { name: "Set it up" }),
    );

    expect(await heading("Setting up your Claude plan on Mac mini")).toBeVisible();
    expect(within(stepOf("Install Claude Code")).getByText("On Mac mini, run:")).toBeVisible();
    expect(
      within(stepOf("Install Claude Code")).getByText(
        "curl -fsSL https://claude.ai/install.sh | bash",
      ),
    ).toBeVisible();
    const use = screen.getByRole("button", { name: "Use my Claude plan" });
    expect(use).toBeDisabled();
    expect(here.isInstalling("claude")).toBe(false);

    engine.modelKey.claude = "signed-out";
    await user.click(screen.getByRole("button", { name: "Check again" }));

    expect(await screen.findByText("Claude Code installed")).toBeVisible();
    expect(within(stepOf("Sign in with Claude")).getByText("claude setup-token")).toBeVisible();
    expect(use).toBeDisabled();
    await user.type(screen.getByLabelText("Sign-in token"), TOKEN);
    expect(use).toBeEnabled();
    await user.click(use);

    expect(await heading("Let Atlas in on this Mac.")).toBeVisible();
    expect(engine.modelKey.view.use).toBe("claude-subscription");
    expect(engine.modelKey.token).toBe(TOKEN);
    expect(here.isSigningIn("claude")).toBe(false);
  });

  it("sets ChatGPT up with Codex's device sign-in there, and Check again ticks it off", async () => {
    const { user, here, engine } = await openedElsewhere();

    await user.click(
      await within(rowOf("My ChatGPT plan")).findByRole("button", { name: "Set it up" }),
    );

    expect(await heading("Setting up your ChatGPT plan on Mac mini")).toBeVisible();
    expect(screen.getByText("Codex installed")).toBeVisible();
    const signIn = stepOf("Sign in with ChatGPT");
    expect(within(signIn).getByText("codex login --device-auth")).toBeVisible();
    expect(signIn).toHaveTextContent("On Mac mini, run:codex login --device-auth");
    expect(signIn).toHaveTextContent(
      "Then open the page it shows, here or on any computer, and enter its code.",
    );
    const use = screen.getByRole("button", { name: "Use my ChatGPT plan" });
    expect(use).toBeDisabled();

    engine.modelKey.codex = "signed-in";
    await user.click(screen.getByRole("button", { name: "Check again" }));

    expect(await screen.findByText("Signed in with ChatGPT")).toBeVisible();
    expect(use).toBeEnabled();
    await user.click(use);

    expect(await heading("Let Atlas in on this Mac.")).toBeVisible();
    expect(engine.modelKey.view.use).toBe("chatgpt-subscription");
    expect(here.isInstalling("chatgpt") || here.isSigningIn("chatgpt")).toBe(false);
  });

  it("Set it up waits until main says where Atlas runs, though that engine's answer is at hand", async () => {
    const here = new FakeSelfHosting();
    const engine = new FakeEngine();
    engine.modelKey.noKeyFile();
    window.atlas = {
      platform: "darwin",
      selfHosting: here.bridge,
      connection: () => new Promise<never>(() => undefined),
    } as never;
    const client = new QueryClient();
    const asksNothing = {} as EngineClient;
    const missing = {
      state: "missing",
      account: null,
      atlas: null,
      install: "install it",
      sign_in: "sign it in",
    } as const;
    client.setQueryData(programsQuery(asksNothing).queryKey, { claude: missing, chatgpt: missing });
    render(
      <QueryClientProvider client={client}>
        <EngineContext value={asksNothing}>
          <ChooseAi model={engine.modelKey.view} />
        </EngineContext>
      </QueryClientProvider>,
    );

    const claude = rowOf("My Claude plan");
    expect(within(claude).getByText("Looking for Claude Code on this computer…")).toBeVisible();
    expect(within(claude).getByRole("button", { name: "Set it up" })).toBeDisabled();
  });

  it("a token Claude refuses says why, in the engine's words", async () => {
    const { user, engine } = await openedElsewhere("signed-out");

    await user.click(
      await within(rowOf("My Claude plan")).findByRole("button", { name: "Set it up" }),
    );
    await user.type(await screen.findByLabelText("Sign-in token"), "not-a-token");
    await user.click(screen.getByRole("button", { name: "Use my Claude plan" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Claude didn't take that token.");
    expect(engine.modelKey.view.use).toBe("needs-key");
  });
});
