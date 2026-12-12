// Onboarding's Connect your mail and calendar
// (docs/adr/2026-12-05-welcome-has-one-key-and-onboarding-offers-the-mail.md).
import { act, fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Provider } from "../../src/contract/generated";
import type { ServerConnection } from "../../src/preload/bridge";
import { eventually } from "./eventually";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";
import { FakeSelfHosting } from "./fake-self-hosting";
import { openMainWindow, statuses } from "./open-main-window";
import { agreeToGoogle } from "./google-notice";

const DANA = "dana@northwind.io";

const SELF_HOSTED: ServerConnection = {
  serverUrl: "http://127.0.0.1:8700",
  token: "engine-token",
  selfHosted: true,
};

const heading = (name: string) => screen.findByRole("heading", { level: 1, name });
const rowOf = (name: string) => screen.getByRole("listitem", { name });
const rows = () =>
  within(screen.getByRole("list", { name: "Mail and calendar" }))
    .getAllByRole("listitem")
    .map((row) => row.getAttribute("aria-label"));
const comeBack = () =>
  act(async () => {
    fireEvent.focus(window);
  });

async function onboarding({
  platform = "darwin",
  builtIn = ["google", "microsoft"],
  server = SELF_HOSTED,
  engine = new FakeEngine(),
}: {
  platform?: string;
  builtIn?: Provider[];
  server?: ServerConnection;
  engine?: FakeEngine;
} = {}) {
  for (const provider of builtIn) engine.offerBuiltInApp(provider);
  const computer = new FakeComputer({ onboarded: false });
  const page = await openMainWindow({
    server,
    engine,
    computer,
    platform,
    bridge: { selfHosting: new FakeSelfHosting().bridge },
  });
  return { ...page, engine, computer };
}

describe("Connect your mail and calendar", () => {
  it("follows Which AI on this Mac, offering Google and Microsoft in plain words", async () => {
    const engine = new FakeEngine();
    engine.modelKey.noKeyFile();
    const { user } = await onboarding({ engine });
    await heading("Choose your AI");
    expect(await screen.findByText("Step 1 of 3")).toBeVisible();

    await user.click(await within(rowOf("Claude")).findByRole("button", { name: "Continue" }));
    await user.click(
      within(rowOf("Claude")).getByRole("button", { name: "I understand, use Claude" }),
    );

    expect(await heading("Connect your mail and calendar")).toBeVisible();
    expect(screen.getByText("Step 2 of 3")).toBeVisible();
    expect(
      screen.getByText("Atlas reads them to find the emails and meetings that need you."),
    ).toBeVisible();
    expect(
      screen.getByText("Signing in goes straight to Google or Microsoft and back to this Mac."),
    ).toBeVisible();
    expect(rows()).toEqual(["Google", "Microsoft"]);
    expect(within(rowOf("Google")).getByText("Gmail and Google Calendar")).toBeVisible();
    expect(within(rowOf("Microsoft")).getByText("Outlook mail and calendar")).toBeVisible();
    expect(within(rowOf("Google")).getByRole("button", { name: "Connect Google" })).toBeVisible();
    expect(
      within(rowOf("Microsoft")).getByRole("button", { name: "Connect Microsoft" }),
    ).toBeVisible();
    expect(screen.getByRole("button", { name: "Skip for now" })).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Skip for now" }));
    expect(await heading("Let Atlas in on this Mac.")).toBeVisible();
    expect(screen.getByText("Step 3 of 3")).toBeVisible();
  });

  it("Connect starts the provider's own sign-in in the browser, and the row says Connected once it lands", async () => {
    const { user, engine, openSignIn } = await onboarding();
    await heading("Connect your mail and calendar");

    await user.click(within(rowOf("Google")).getByRole("button", { name: "Connect Google" }));
    const notice = screen.getByRole("dialog", { name: "Connect Google" });
    expect(notice).toHaveTextContent("here's what Atlas does with your Google data.");
    expect(openSignIn).not.toHaveBeenCalled();
    await agreeToGoogle(user, notice);

    await eventually(() => expect(openSignIn).toHaveBeenCalledTimes(1));
    expect(String(openSignIn.mock.calls[0]?.[0])).toMatch(/^https:\/\/accounts\.google\.com\//);
    expect(within(rowOf("Google")).getByRole("status")).toHaveTextContent(
      "Sign in to Google in your browser.",
    );

    engine.connect(DANA);
    await comeBack();

    const google = rowOf("Google");
    expect(await within(google).findByText("Connected")).toBeVisible();
    expect(within(google).getByText(DANA)).toBeVisible();
    expect(within(google).queryByRole("button")).toBeNull();
    expect(screen.getByRole("heading", { name: "Connect your mail and calendar" })).toBeVisible();
  });

  it("shows a provider already connected as Connected, with its account", async () => {
    const engine = new FakeEngine();
    engine.connectMicrosoft("dana@contoso.com");
    await onboarding({ engine });
    await heading("Connect your mail and calendar");

    const microsoft = rowOf("Microsoft");
    expect(within(microsoft).getByText("Connected")).toBeVisible();
    expect(within(microsoft).getByText("dana@contoso.com")).toBeVisible();
    expect(within(microsoft).queryByRole("button")).toBeNull();
    expect(within(rowOf("Google")).getByRole("button", { name: "Connect Google" })).toBeVisible();
  });

  it("Skip for now goes on to Let Atlas in, connecting nothing", async () => {
    const { user, engine } = await onboarding();
    await heading("Connect your mail and calendar");

    await user.click(screen.getByRole("button", { name: "Skip for now" }));

    expect(await heading("Let Atlas in on this Mac.")).toBeVisible();
    expect(engine.connections).toEqual([]);
  });

  it("offers only the provider the engine signs in to at one press", async () => {
    await onboarding({ builtIn: ["google"] });

    expect(await heading("Connect your mail and calendar")).toBeVisible();
    expect(rows()).toEqual(["Google"]);
  });

  it("says this PC on Windows", async () => {
    await onboarding({ platform: "win32" });

    expect(await heading("Connect your mail and calendar")).toBeVisible();
    expect(
      await screen.findByText(
        "Signing in goes straight to Google or Microsoft and back to this PC.",
      ),
    ).toBeVisible();
  });

  it("on Linux, Skip for now goes straight on to Home, as Linux asks for no permission", async () => {
    const { user, computer } = await onboarding({ platform: "linux" });
    await heading("Connect your mail and calendar");
    expect(document.body.textContent).not.toMatch(/Mac/);

    await user.click(screen.getByRole("button", { name: "Skip for now" }));

    expect(await screen.findByRole("navigation", { name: "Atlas" })).toBeInTheDocument();
    expect(computer.onboarded).toBe(true);
    await eventually(() => expect(statuses()).toContain("Welcome in. Ask Atlas anything here."));
  });

  it("Reopen restarts Google's sign-in without reopening the notice, and a refusal shows an alert", async () => {
    const { user, engine, openSignIn } = await onboarding();
    await heading("Connect your mail and calendar");

    await user.click(within(rowOf("Google")).getByRole("button", { name: "Connect Google" }));
    await agreeToGoogle(user, screen.getByRole("dialog", { name: "Connect Google" }));
    await eventually(() => expect(openSignIn).toHaveBeenCalledTimes(1));

    await user.click(within(rowOf("Google")).getByRole("button", { name: "Reopen" }));
    await eventually(() => expect(openSignIn).toHaveBeenCalledTimes(2));
    expect(screen.queryByRole("dialog")).toBeNull();

    engine.signInProblem = {
      provider: "google",
      text: "Not connected: you said no on Google's page. You can connect from Atlas any time.",
      admin_link: null,
    };
    await comeBack();

    expect(await within(rowOf("Google")).findByRole("alert")).toHaveTextContent(
      "Not connected: you said no on Google's page.",
    );
  });
});

describe("no Connect your mail and calendar", () => {
  it("where the engine has no built-in app, so Connect would need the user's own app first", async () => {
    const engine = new FakeEngine();
    engine.offerOwnApp("google");
    engine.offerOwnApp("microsoft");
    await onboarding({ engine, builtIn: [] });

    expect(await heading("Let Atlas in on this Mac.")).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Connect your mail and calendar" })).toBeNull();
  });

  it("when the engine can't say whether it has an AI, so onboarding goes on to Let Atlas in", async () => {
    const engine = new FakeEngine();
    engine.handlers["model_key.get"] = (_params, { refuse }) =>
      refuse({ code: -32603, message: "The model key couldn't be read." });
    await onboarding({ engine });

    expect(await heading("Let Atlas in on this Mac.")).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Connect your mail and calendar" })).toBeNull();
  });

  it("on Esoteria's server, which isn't a Self-hosted Atlas", async () => {
    await onboarding({
      builtIn: [],
      server: { serverUrl: "https://atlas.example.com", token: "desktop-key" },
    });

    expect(await heading("Let Atlas in on this Mac.")).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Connect your mail and calendar" })).toBeNull();
  });
});
