// The Secret request card in a chat: under Atlas's
// reply, a masked box to paste a key into, "Stored securely, never shown to Atlas", and Dismiss and
// Submit. The value goes only on `secret_request.submit`, never into the chat, and the box is
// emptied once it is sent; the card then says the key is saved and how commands use it. Settings
// lists saved secrets by name, adds and deletes them.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { SecretRequest } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, signIn } from "./open-main-window";
import { engineDoes, openSessionPage } from "./open-session";

const KEY = "sk_test_fakeDesktopSecretValue1";

const STRIPE = (sessionId: string): Omit<SecretRequest, "state" | "asked_at"> => ({
  id: "secret-1",
  session_id: sessionId,
  tool_call_id: "call-1",
  name: "STRIPE_API_KEY",
  label: "Stripe API key",
  description: "From Stripe's Developers › API keys, to pull this month's invoices.",
});

async function asked(engine: FakeEngine) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Pull this month's Stripe invoices{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    engine.secrets.ask(STRIPE(run.sessionId));
    run.complete("");
  });
  const card = within(await screen.findByRole("region", { name: "Stripe API key" }));
  return { ...opened, run, card };
}

it("asks under Atlas's reply with a masked box, saying it is never shown to Atlas", async () => {
  const { card } = await asked(new FakeEngine());

  expect(
    card.getByText("From Stripe's Developers › API keys, to pull this month's invoices."),
  ).toBeVisible();
  expect(card.getByText("Stored securely, never shown to Atlas.")).toBeVisible();
  expect(card.getByLabelText("Stripe API key")).toHaveAttribute("type", "password");
  expect(card.getByLabelText("Stripe API key")).toHaveAttribute(
    "placeholder",
    "Paste your Stripe API key",
  );
  expect(card.getAllByRole("button").map((key) => key.textContent)).toEqual(["Dismiss", "Submit"]);
  expect(card.getByRole("button", { name: "Submit" })).toBeDisabled();
});

it("sends the key on its own request only, empties the box and says it is saved", async () => {
  const engine = new FakeEngine();
  const { user, card } = await asked(engine);

  await user.type(card.getByLabelText("Stripe API key"), KEY);
  await user.click(card.getByRole("button", { name: "Submit" }));

  await waitFor(() => expect(engine.secrets.saved.get("STRIPE_API_KEY")).toBe(KEY));
  await waitFor(() =>
    expect(
      within(screen.getByRole("region", { name: "Stripe API key" })).getByRole("status"),
    ).toHaveTextContent("SavedCommands on your cloud computer use it as $STRIPE_API_KEY."),
  );
  expect(document.body.textContent).not.toContain(KEY);
  const sent = engine.requests.filter((request) => request.method !== "secret_request.submit");
  expect(JSON.stringify(sent)).not.toContain(KEY);
});

it("empties the box as the key is sent, before the engine answers", async () => {
  const engine = new FakeEngine();
  const { user, card } = await asked(engine);

  await user.type(card.getByLabelText("Stripe API key"), KEY);
  engine.answering = false;
  await user.click(card.getByRole("button", { name: "Submit" }));

  await waitFor(() =>
    expect(engine.requests.map((request) => request.method)).toContain("secret_request.submit"),
  );
  expect(card.getByLabelText("Stripe API key")).toHaveValue("");
});

it("dismisses, saving nothing", async () => {
  const engine = new FakeEngine();
  const { user, card } = await asked(engine);

  await user.click(card.getByRole("button", { name: "Dismiss" }));

  await waitFor(() =>
    expect(
      within(screen.getByRole("region", { name: "Stripe API key" })).getByRole("status"),
    ).toHaveTextContent("Dismissed"),
  );
  expect(engine.secrets.saved.size).toBe(0);
});

it("Settings lists secrets by name, adds one with a masked value and deletes it", async () => {
  const engine = new FakeEngine();
  engine.secrets.saved.set("APIFY_TOKEN", "apify_value_never_shown");
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Settings");
  await user.click(
    within(screen.getByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: "Privacy and vault",
    }),
  );
  await user.click(await screen.findByRole("radio", { name: /^Secrets/ }));
  const secrets = within(await screen.findByRole("region", { name: "Secrets" }));

  expect(await secrets.findByText("APIFY_TOKEN")).toBeVisible();
  expect(document.body.textContent).not.toContain("apify_value_never_shown");

  await user.click(secrets.getByRole("button", { name: /Add a secret/ }));
  await user.type(secrets.getByLabelText("Name"), "OPENAI_API_KEY");
  await user.type(secrets.getByLabelText("Value"), "sk-openai-desktop-value");
  expect(secrets.getByLabelText("Value")).toHaveAttribute("type", "password");
  await user.click(secrets.getByRole("button", { name: "Save" }));
  expect(await secrets.findByText("OPENAI_API_KEY")).toBeVisible();
  expect(engine.secrets.saved.get("OPENAI_API_KEY")).toBe("sk-openai-desktop-value");

  await user.click(secrets.getByRole("button", { name: "Delete APIFY_TOKEN" }));
  await user.click(secrets.getByRole("button", { name: "Delete APIFY_TOKEN" }));
  await waitFor(() => expect(secrets.queryByText("APIFY_TOKEN")).toBeNull());
  expect(engine.secrets.saved.has("APIFY_TOKEN")).toBe(false);
});

it("Settings empties a secret's box on Save, so a refused one keeps nothing typed on the page", async () => {
  const engine = new FakeEngine();
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Settings");
  await user.click(
    within(screen.getByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: "Privacy and vault",
    }),
  );
  await user.click(await screen.findByRole("radio", { name: /^Secrets/ }));
  const secrets = within(await screen.findByRole("region", { name: "Secrets" }));
  await user.click(secrets.getByRole("button", { name: /Add a secret/ }));
  await user.type(secrets.getByLabelText("Name"), "PATH");
  await user.type(secrets.getByLabelText("Value"), "sk-typed-then-refused");

  await user.click(secrets.getByRole("button", { name: "Save" }));

  expect(
    await secrets.findByText("PATH is set by the cloud computer itself: choose another name."),
  ).toBeVisible();
  expect(secrets.getByLabelText("Value")).toHaveValue("");
  expect(engine.secrets.saved.size).toBe(0);
});

it("Dismiss does not relabel Submit to Saving while dismissing", async () => {
  const engine = new FakeEngine();
  const { user, card } = await asked(engine);
  engine.answering = false;

  await user.click(card.getByRole("button", { name: "Dismiss" }));

  await waitFor(() =>
    expect(engine.requests.map((request) => request.method)).toContain("secret_request.dismiss"),
  );
  expect(card.getByRole("button", { name: "Submit" })).toBeDisabled();
  expect(card.queryByRole("button", { name: "Saving…" })).toBeNull();
});

it("disables Submit while offline", async () => {
  const engine = new FakeEngine();
  const { user, card } = await asked(engine);

  await user.type(card.getByLabelText("Stripe API key"), KEY);
  expect(card.getByRole("button", { name: "Submit" })).toBeEnabled();

  try {
    signIn.verdict = "unreachable";
    engine.refusing = true;
    await engineDoes(() => engine.drop());

    await waitFor(() => expect(card.getByRole("button", { name: "Submit" })).toBeDisabled());
  } finally {
    signIn.verdict = "signed-in";
    engine.refusing = false;
  }
});
