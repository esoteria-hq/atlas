// A card's main key while Atlas is out of reach: it waits, and a press then is never queued or sent
// once Atlas is back.
import { act, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { SAY_OUT_OF_REACH_MS } from "../../src/renderer/store/reach";
import { FakeEngine } from "./fake-engine";
import { cardOf, openMainWindow, signIn } from "./open-main-window";
import { wait } from "./open-session";
import { decides, EMAIL } from "./spoken-cards";

afterEach(() => {
  vi.useRealTimers();
});

it("pressed while Atlas is out of reach, the yes goes neither then nor once Atlas is back", async () => {
  vi.useFakeTimers();
  const engine = new FakeEngine();
  engine.cards.set(EMAIL.id, { ...structuredClone(EMAIL), place: "approvals" });
  await openMainWindow({ engine });
  fireEvent.click(screen.getByRole("button", { name: /^Needs you/ }));
  await wait(1_000);
  const card = screen.getByRole("region", { name: cardOf(EMAIL.summary) });
  const send = () => within(card).getByRole("button", { name: "Send" });
  expect(send()).toBeEnabled();

  signIn.verdict = "unreachable";
  engine.refusing = true;
  await act(async () => engine.drop());
  await wait(SAY_OUT_OF_REACH_MS);
  expect(send()).toBeDisabled();
  fireEvent.click(send());
  fireEvent.keyDown(send(), { key: "Enter", metaKey: true });

  signIn.verdict = "signed-in";
  engine.refusing = false;
  await wait(3_000);
  expect(send()).toBeEnabled();
  await wait(3_000);
  expect(decides(engine)).toEqual([]);

  fireEvent.click(send());
  await wait(1_000);
  expect(decides(engine).map((request) => request.params)).toMatchObject([
    { approval_id: EMAIL.id, decision: "approve" },
  ]);
});
