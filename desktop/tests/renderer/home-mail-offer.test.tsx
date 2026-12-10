// Home's first screen after onboarding, while the user has no mail connected
// (docs/adr/2026-11-05-onboarding-connects-nothing.md).
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { AccountProvider } from "../../src/contract/generated";
import { FakeAccount } from "./fake-bridge";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { agreeToGoogle } from "./google-notice";

const DANA = "dana@northwind.io";

function waitingForMail(): FakeEngine {
  const engine = new FakeEngine();
  engine.discovery = { ...engine.discovery, state: "waiting" };
  return engine;
}

async function openHome(engine: FakeEngine, provider: AccountProvider | null = "google") {
  const account = new FakeAccount({
    email: DANA,
    signed_in_with: provider,
    devices: [],
    shared_key: false,
    mac_app: null,
  });
  const opened = await openMainWindow({ engine, bridge: { account: account.bridge } });
  await screen.findByText("Connect your email and Atlas starts looking.");
  return opened;
}

const offer = () => screen.findByRole("region", { name: `Signed in as ${DANA}` });
const keysOf = (region: HTMLElement) =>
  within(region)
    .getAllByRole("button")
    .map((key) => key.textContent);
const brings = (region: HTMLElement) =>
  within(region).getByRole("list", { name: "What connecting brings" });
const comeBack = () =>
  act(async () => {
    fireEvent.focus(window);
  });

it("offers the account the user signed in with, its mail and calendar, instead of Connect email", async () => {
  await openHome(waitingForMail());

  const row = await offer();
  expect(within(row).getByText(DANA)).toBeVisible();
  expect(row).not.toHaveTextContent("Signed in as");
  expect(brings(row).textContent).toBe("Gmail and Google Calendar");
  expect(within(brings(row)).getAllByRole("listitem")).toHaveLength(2);
  expect(brings(row).querySelector("svg")).toBeNull();
  expect(keysOf(row)).toEqual(["Not now", "Connect"]);
  expect(within(row).getByRole("button", { name: "Connect Gmail and Calendar" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Connect email" })).toBeNull();
});

it("its key starts that sign-in right there as the account's email, waits, and goes once mail is connected", async () => {
  const engine = waitingForMail();
  const { user } = await openHome(engine);

  await user.click(
    within(await offer()).getByRole("button", { name: "Connect Gmail and Calendar" }),
  );
  expect(engine.loginHints).toEqual([]);
  await agreeToGoogle(user, screen.getByRole("dialog", { name: "Connect Google" }));

  await waitFor(() => expect(engine.loginHints).toEqual([DANA]));
  expect(screen.queryByRole("dialog")).toBeNull();
  const waiting = await screen.findByRole("region", { name: "Waiting for Google" });
  expect(within(waiting).getByRole("status")).toHaveTextContent(
    "Sign in to Google in your browser.",
  );
  expect(keysOf(waiting)).toEqual(["Not now", "Reopen"]);

  engine.connect(DANA);
  await comeBack();

  expect(await screen.findByText("Atlas hasn't found anything yet today.")).toBeVisible();
  expect(screen.queryByRole("region", { name: "Waiting for Google" })).toBeNull();
  expect(screen.queryByRole("region", { name: `Signed in as ${DANA}` })).toBeNull();
  expect(screen.queryByRole("button", { name: "Connect email" })).toBeNull();
});

const widthOf = (region: HTMLElement) =>
  [...region.classList].find((name) => /^w-\[[^\]]+\]$/.test(name));
const coloursOf = (mark: HTMLElement) =>
  [...mark.querySelectorAll("[fill]")].map((part) => part.getAttribute("fill"));

it("wears Google's own four-colour mark and keeps one width while it waits for Google", async () => {
  const { user } = await openHome(waitingForMail());

  const row = await offer();
  const width = widthOf(row);
  expect(width).toBeDefined();
  expect(coloursOf(within(row).getByRole("img", { name: "Google" }))).toEqual([
    "#EA4335",
    "#4285F4",
    "#FBBC05",
    "#34A853",
  ]);

  await user.click(within(row).getByRole("button", { name: "Connect Gmail and Calendar" }));
  await agreeToGoogle(user, screen.getByRole("dialog", { name: "Connect Google" }));

  const waiting = await screen.findByRole("region", { name: "Waiting for Google" });
  expect(widthOf(waiting)).toBe(width);
  expect(within(waiting).getByRole("img", { name: "Google" })).toBeInTheDocument();
});

it("Not now folds the offer to Connect email, and it stays folded in a new window", async () => {
  const { user } = await openHome(waitingForMail());

  await user.click(within(await offer()).getByRole("button", { name: "Not now" }));

  expect(screen.getByRole("button", { name: "Connect email" })).toBeVisible();
  expect(screen.queryByRole("region", { name: `Signed in as ${DANA}` })).toBeNull();

  cleanup();
  await openHome(waitingForMail());

  expect(await screen.findByRole("button", { name: "Connect email" })).toBeVisible();
  expect(screen.queryByRole("region", { name: `Signed in as ${DANA}` })).toBeNull();
});

it("a Microsoft account is offered in Outlook's words", async () => {
  await openHome(waitingForMail(), "microsoft");

  const row = await offer();
  expect(brings(row).textContent).toBe("Outlook mail and Outlook Calendar");
  expect(keysOf(row)).toEqual(["Not now", "Connect"]);
  expect(within(row).getByRole("button", { name: "Connect Outlook and Calendar" })).toBeVisible();
  expect(within(row).getByRole("img", { name: "Microsoft" })).toBeInTheDocument();
});

it.each([
  ["an account signed in with neither Google nor Microsoft", null, ["google", "microsoft"]],
  ["a server that can't sign in to Google", "google", ["microsoft", "slack"]],
] as const)("%s gets today's Connect email", async (_case, provider, providers) => {
  const engine = waitingForMail();
  engine.providers = [...providers];
  await openHome(engine, provider);

  expect(await screen.findByRole("button", { name: "Connect email" })).toBeVisible();
  expect(screen.queryByRole("region", { name: `Signed in as ${DANA}` })).toBeNull();
  expect(screen.queryByRole("button", { name: /^Connect (Gmail|Outlook)/ })).toBeNull();
});

it("Reopen restarts Google's sign-in without reopening the notice, and a refusal shows an alert", async () => {
  const engine = waitingForMail();
  const { user } = await openHome(engine);

  await user.click(
    within(await offer()).getByRole("button", { name: "Connect Gmail and Calendar" }),
  );
  await agreeToGoogle(user, screen.getByRole("dialog", { name: "Connect Google" }));
  const waiting = await screen.findByRole("region", { name: "Waiting for Google" });

  await user.click(within(waiting).getByRole("button", { name: "Reopen" }));
  await waitFor(() =>
    expect(engine.requests.filter((request) => request.method === "connection.start")).toHaveLength(
      2,
    ),
  );
  expect(screen.queryByRole("dialog")).toBeNull();

  engine.signInProblem = {
    provider: "google",
    text: "Not connected: you said no on Google's page. You can connect from Atlas any time.",
    admin_link: null,
  };
  await comeBack();

  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Not connected: you said no on Google's page.",
  );
});
