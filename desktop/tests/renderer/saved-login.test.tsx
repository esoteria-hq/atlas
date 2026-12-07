// The saved-login row in a chat: a fill of a saved login is a row
// under Atlas's reply with the site, "Saved login · {username}" and a pill (Filling…, Filled,
// Failed), with no keys. A Vault login on a website it isn't saved for asks first, a small card
// with the lookalike warning under it and Don't allow · Allow; once answered it shows the fill's
// row, or shrinks to its settled line.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { SavedLoginRow } from "../../src/contract/generated";
import { UNDO_MS } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage, wait } from "./open-session";

const EMAIL = "dana@acme-widgets.example";
const WARNING =
  "Only allow this if it's the same service as the saved site. A lookalike site could take your password.";

const FILLING = (sessionId: string): Omit<SavedLoginRow, "asked_at"> => ({
  id: "row-1",
  session_id: sessionId,
  tool_call_id: "call-1",
  source: "vault",
  site: "https://app.acme-widgets.example",
  title: "Acme",
  username: EMAIL,
  saved_for: [],
  state: "filling",
  reason: "",
});

const ASKING = (sessionId: string): Omit<SavedLoginRow, "asked_at"> => ({
  ...FILLING(sessionId),
  site: "https://login.acme-widgets.example",
  saved_for: ["https://app.acme-widgets.example", "https://acme-widgets.example"],
  state: "asking",
});

afterEach(() => void vi.useRealTimers());

async function filling(engine: FakeEngine, row = FILLING) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Sign in to Acme for me{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "browser_fill", {});
    engine.savedLogins.show(row(run.sessionId));
  });
  return { ...opened, run };
}

it("a fill is a row with the site, the username and a pill, and no keys", async () => {
  const engine = new FakeEngine();
  await filling(engine);

  const row = within(
    await screen.findByRole("region", { name: "Saved login · app.acme-widgets.example" }),
  );
  expect(row.getByText("app.acme-widgets.example")).toBeVisible();
  expect(row.getByText(`Saved login · ${EMAIL}`)).toBeVisible();
  expect(row.getByText("Filling…")).toBeVisible();
  expect(row.queryAllByRole("button")).toEqual([]);

  await engineDoes(() => engine.savedLogins.settle("row-1", "filled"));
  await waitFor(() => expect(row.getByText("Filled")).toBeVisible());
});

it("a fill that failed says so with the cloud computer's words", async () => {
  const engine = new FakeEngine();
  await filling(engine);

  await engineDoes(() =>
    engine.savedLogins.settle("row-1", "failed", "The page didn't take the value."),
  );

  const row = within(
    await screen.findByRole("region", { name: "Saved login · app.acme-widgets.example" }),
  );
  await waitFor(() => expect(row.getByText("Failed")).toBeVisible());
  expect(row.getByText("The page didn't take the value.")).toBeVisible();
});

it("a password manager's fill names the manager where the username would be", async () => {
  const engine = new FakeEngine();
  await filling(engine, (sessionId) => ({
    ...FILLING(sessionId),
    source: "1password",
    title: "1Password",
    username: "",
  }));

  const row = within(
    await screen.findByRole("region", { name: "Saved login · app.acme-widgets.example" }),
  );
  expect(row.getByText("Saved login · 1Password")).toBeVisible();
});

it("a new website asks first, with the lookalike warning under the card", async () => {
  const engine = new FakeEngine();
  await filling(engine, ASKING);

  const card = within(
    await screen.findByRole("region", {
      name: "Also use your Acme login on login.acme-widgets.example?",
    }),
  );
  expect(card.getByText("Saved for app.acme-widgets.example, acme-widgets.example")).toBeVisible();
  expect(card.getAllByRole("button").map((key) => key.textContent)).toEqual([
    "Don't allow",
    "Allow",
  ]);
  expect(screen.getByText(WARNING)).toBeVisible();
});

it("a new website's Allow is a click only: no words are offered or taken for it", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const { compose } = await filling(engine, ASKING);
  const card = await screen.findByRole("region", {
    name: "Also use your Acme login on login.acme-widgets.example?",
  });
  expect(card.querySelector("[data-card-say]")?.textContent ?? "").toBe("");

  for (const [words, key] of [
    ["Allow", "Allow"],
    ["allow it", "Allow"],
    ["yes", "Allow"],
    ["Don't allow", "Don't allow"],
  ] as const) {
    engine.reader.fits(words, key);
    const heard = await act(() => compose.say(words, { confirm: false }));
    expect(heard.kind).not.toBe("acted");
  }
  await wait(UNDO_MS);

  expect(engine.savedLogins.pressed).toEqual([]);
  expect(within(card).getByRole("button", { name: "Allow" })).toBeEnabled();
});

it("Allow fills it there and the card becomes the fill's row; the chat carries on", async () => {
  const engine = new FakeEngine();
  const { user } = await filling(engine, ASKING);
  const card = within(
    await screen.findByRole("region", {
      name: "Also use your Acme login on login.acme-widgets.example?",
    }),
  );

  await user.click(card.getByRole("button", { name: "Allow" }));

  expect(engine.savedLogins.pressed).toEqual([{ row_id: "row-1", press: "allow" }]);
  const row = within(
    await screen.findByRole("region", { name: "Saved login · login.acme-widgets.example" }),
  );
  expect(row.getByText("Filled")).toBeVisible();
  expect((await engine.nextRun()).prompt).toBe("Allow.");
});

it("Don't allow shrinks the card to its settled line and the chat carries on", async () => {
  const engine = new FakeEngine();
  const { user } = await filling(engine, ASKING);
  const name = "Also use your Acme login on login.acme-widgets.example?";
  const card = within(await screen.findByRole("region", { name }));

  await user.click(card.getByRole("button", { name: "Don't allow" }));

  expect(engine.savedLogins.pressed).toEqual([{ row_id: "row-1", press: "decline" }]);
  await waitFor(() =>
    expect(within(screen.getByRole("region", { name })).getByRole("status")).toHaveTextContent(
      "Not allowedYour Acme login",
    ),
  );
  expect(screen.queryByRole("button", { name: "Allow" })).toBeNull();
  expect((await engine.nextRun()).prompt).toBe("Don't allow.");
});

it("the row stays under the reply once the reply is done", async () => {
  const engine = new FakeEngine();
  const { run } = await filling(engine);
  await engineDoes(() => {
    engine.savedLogins.settle("row-1", "filled");
    run.toolComplete("call-1", "browser_fill", true, "Filled the sign-in fields.");
    run.complete("Signed in.");
  });

  const row = within(
    await screen.findByRole("region", { name: "Saved login · app.acme-widgets.example" }),
  );
  expect(row.getByText("Filled")).toBeVisible();
});

it("a fill that settles after the reply ended changes its row without reading the chat again", async () => {
  const engine = new FakeEngine();
  const { run } = await filling(engine);
  await engineDoes(() => run.complete("Signed in."));
  const row = within(
    await screen.findByRole("region", { name: "Saved login · app.acme-widgets.example" }),
  );
  const reads = () =>
    engine.requests.filter((request) =>
      ["session.resume", "session.history"].includes(request.method),
    ).length;
  const before = reads();

  await engineDoes(() => engine.savedLogins.settle("row-1", "filled"));

  await waitFor(() => expect(row.getByText("Filled")).toBeVisible());
  expect(reads()).toBe(before);
});
