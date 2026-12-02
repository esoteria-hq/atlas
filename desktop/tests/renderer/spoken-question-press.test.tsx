// A press on a chat card's key while its question shows (V7, Q-R6): the yes, pressed, at once.
// Run 2026-11-16-14-03-00-20: Book on a chat's invite, its question showing, did nothing. The
// question's line had left the chat 33 px short of its end, and the press, aiming at the card,
// drew the chat again, which jumped to its end under the pointer: the release landed off Book.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { $asking, $heard, $inView, $needsClick, $target } from "../../src/renderer/store/voice";
import { INVITE } from "./approvals-world";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { engineDoes, messageBox } from "./open-session";
import { decides, EMAIL, OLDER, ruled } from "./spoken-cards";

afterEach(() => {
  $target.set(null);
  $inView.set(null);
  $heard.set({});
  $asking.set(null);
  $needsClick.set(null);
});

const QUESTION = "Invite priya@acme.com to Intro call?";
const ASKS = { question: QUESTION, wait_ms: 30_000 };
const NEWEST: ApprovalCard = { ...OLDER, id: "card-newest", summary: "Email to lee@hooli.com" };

/** The chat's log as the window drew it: 560 px shown of 1,000, scrolled to `top`. */
function layOut(log: HTMLElement, top: number) {
  let at = top;
  const end = 1_000 - 560;
  Object.defineProperties(log, {
    scrollHeight: { configurable: true, get: () => 1_000 },
    clientHeight: { configurable: true, get: () => 560 },
    scrollTop: {
      configurable: true,
      get: () => at,
      set: (value: number) => {
        at = Math.max(0, Math.min(end, value));
      },
    },
  });
}

describe("a press on a chat card's key while its question shows", () => {
  it.each([
    ["an invite's Book", INVITE, "Book"],
    ["an email's Send", EMAIL, "Send"],
  ])("%s decides at once, the chat standing still under the pointer", async (_, card, yes) => {
    const engine = new FakeEngine();
    const page = await openMainWindow({ engine });
    await page.user.type(messageBox(), "Get the Acme pilot moving{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      [OLDER, card, NEWEST].forEach((one, i) =>
        run.proposeCard(
          `call-${i}`,
          ruled({ ...one, place: "chat", session_id: run.sessionId }, ASKS),
        ),
      );
      run.complete("They wait for your yes.");
    });
    const shown = (await screen.findAllByRole("region", { name: card.summary })).at(-1);
    if (!shown) throw new Error("The chat's card is not drawn.");
    await page.user.click(shown);
    expect(await page.say("yes")).toEqual({ kind: "asked" });
    await within(shown).findByText(QUESTION);
    const log = screen.getByRole("log", { name: "Messages" });
    layOut(log, 1_000 - 560 - 33);

    const key = within(shown).getByRole("button", { name: yes });
    await page.user.pointer({ keys: "[MouseLeft>]", target: key });
    expect(log.scrollTop).toBe(1_000 - 560 - 33);
    await page.user.pointer({ keys: "[/MouseLeft]", target: key });

    await waitFor(() => expect(decides(engine)).toHaveLength(1));
    expect(decides(engine)[0]?.params).toMatchObject({ approval_id: card.id, by: "pressed" });
  });
});
