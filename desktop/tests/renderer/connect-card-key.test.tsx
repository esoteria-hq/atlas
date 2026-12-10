// A Connect card for an app that connects with a key asks for the key in the chat:
// "Instantly · API key", "Instantly API key", where to find it, one masked field,
// "Stored securely, never shown to Atlas", Not now and Save. Save goes to the engine
// (`connect_card.save_key`), which saves it as the Connectors page does; a key Instantly refuses says
// so on the card, which stays open; once saved the card shrinks to "Instantly · Saved · Saved
// securely and kept private" and Atlas carries on.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { RPC_ERROR_CODES, type ConnectCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage } from "./open-session";

const HEADING = "Instantly API key";
const HINT = "In Instantly, open Settings, then Integrations, then API Keys.";
const KEY = "inst-key-acme-0123456789";

const asked = (sessionId: string): Omit<ConnectCard, "state" | "asked_at"> => ({
  id: "connect-1",
  session_id: sessionId,
  tool_call_id: "call-1",
  connector: "instantly",
  name: "Instantly",
  why: "To read your campaigns' replies.",
  category: "answer",
  category_reason: "",
  key_help: { words: HINT, link: "https://app.instantly.ai/app/settings/integrations" },
});

async function askedForKey(engine: FakeEngine) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "How are my campaigns doing?{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "ask_to_connect", { connector: "instantly", why: "replies" });
    run.toolComplete("call-1", "ask_to_connect", true, "Asked the user to connect Instantly.");
    engine.fixes.askToConnect(asked(run.sessionId));
    run.complete("Paste your Instantly key and I'll carry on.");
  });
  const card = within(await screen.findByRole("region", { name: HEADING }));
  return { ...opened, card, field: card.getByLabelText(HEADING) };
}

it("asks for the key in the chat: where to find it, one masked field, Not now and Save", async () => {
  const { card, field } = await askedForKey(new FakeEngine());

  expect(card.getByText("Instantly · API key")).toBeVisible();
  expect(card.getByRole("heading", { name: HEADING })).toBeVisible();
  expect(card.getByText(HINT)).toBeVisible();
  expect(field).toHaveAttribute("type", "password");
  expect(card.getByText("Stored securely, never shown to Atlas")).toBeVisible();
  expect(card.getAllByRole("button").map((key) => key.textContent)).toEqual(["Not now", "Save"]);
  expect(card.queryByRole("button", { name: "Connect" })).toBeNull();
});

it("a key Instantly refuses says so on the card, which stays open", async () => {
  const engine = new FakeEngine();
  const { user, card, field } = await askedForKey(engine);

  await user.type(field, "inst-key-wrong");
  await user.click(card.getByRole("button", { name: "Save" }));

  expect(await card.findByText(/didn't accept that key/)).toBeVisible();
  expect(card.getByRole("button", { name: "Save" })).toBeEnabled();
  expect(engine.fixes.connectCards[0]?.state).toBe("waiting");
  expect(engine.connections).toEqual([]);
});

it("Save keeps the key where Connectors does, settles as Saved and Atlas carries on", async () => {
  const engine = new FakeEngine();
  engine.instantlyKey(KEY, "Acme Outbound");
  const { user, card, field } = await askedForKey(engine);

  await user.type(field, KEY);
  await user.click(card.getByRole("button", { name: "Save" }));

  await waitFor(() =>
    expect(
      engine.requests.find((request) => request.method === "connect_card.save_key")?.params,
    ).toEqual({ card_id: "connect-1", key: KEY }),
  );
  expect((await engine.nextRun()).prompt).toBe("I connected Instantly: carry on.");
  expect(engine.connections.map((each) => [each.provider, each.name])).toEqual([
    ["instantly", "Acme Outbound"],
  ]);
  const settled = within(await screen.findByRole("region", { name: HEADING }));
  expect(await settled.findByText("Saved")).toBeVisible();
  expect(settled.getByText("Instantly")).toBeVisible();
  expect(settled.getByText("Saved securely and kept private")).toBeVisible();
  expect(settled.queryByRole("button", { name: "Save" })).toBeNull();
  expect(document.body.innerHTML).not.toContain(KEY);
});

it("Not now puts it off as on any Connect card", async () => {
  const engine = new FakeEngine();
  const { user, card } = await askedForKey(engine);

  await user.click(card.getByRole("button", { name: "Not now" }));

  expect((await engine.nextRun()).prompt).toBe("Not now: do what you can without Instantly.");
  const putOff = within(await screen.findByRole("region", { name: HEADING }));
  expect(await putOff.findByText("Not now")).toBeVisible();
  expect(putOff.queryByRole("button", { name: "Save" })).toBeNull();
});

it("pressing Enter in the key field saves the key and never fires Not now", async () => {
  const engine = new FakeEngine();
  engine.instantlyKey(KEY, "Acme Outbound");
  const { user, field } = await askedForKey(engine);

  await user.type(field, `${KEY}{Enter}`);

  await waitFor(() =>
    expect(
      engine.requests.find((request) => request.method === "connect_card.save_key")?.params,
    ).toEqual({ card_id: "connect-1", key: KEY }),
  );
  expect(engine.calls).not.toContain("connect_card.not_now");
});

it("clicking Not now never fires connect_card.save_key", async () => {
  const engine = new FakeEngine();
  const { user, card, field } = await askedForKey(engine);

  await user.type(field, KEY);
  await user.click(card.getByRole("button", { name: "Not now" }));

  await waitFor(() => expect(engine.calls).toContain("connect_card.not_now"));
  expect(engine.calls).not.toContain("connect_card.save_key");
});

it("retrying Save clears a stale refusal so a new request error is shown", async () => {
  const engine = new FakeEngine();
  const { user, card, field } = await askedForKey(engine);

  await user.type(field, "inst-key-wrong");
  await user.click(card.getByRole("button", { name: "Save" }));
  expect(await card.findByText(/didn't accept that key/)).toBeVisible();

  engine.handlers["connect_card.save_key"] = (_params, { refuse }) =>
    refuse({
      code: RPC_ERROR_CODES.UNAVAILABLE,
      message: "Key storage is temporarily unavailable.",
    });
  await user.click(card.getByRole("button", { name: "Save" }));

  expect(await card.findByText("Key storage is temporarily unavailable.")).toBeVisible();
  expect(card.queryByText(/didn't accept that key/)).toBeNull();
});
