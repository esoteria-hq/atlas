// Rule A (RULINGS-R5-VERDICT R113): one lit thing and one black key after every press, and a page
// rests in its arrival state. W1: a Home list shut by Escape stays shut when a Today row takes the
// light, so no second, unlit card appears under it. W3: closing a card on Needs you puts the page
// back on its arrival card, lit. A tall Home folds its Now card while a Today row is open and lights
// it again, held, when the row closes.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { $held } from "../../src/renderer/store/voice";
import { WAITING } from "../../preview/world-cards";
import { routineRun } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, actOf } from "./open-main-window";
import { atMidday } from "./midday";

// Its work is seeded minutes ago and read back as today's: at midnight it would be yesterday's.
atMidday();

const EMAIL = (() => {
  const email = WAITING.find((card) => card.kind === "email.send");
  if (!email) throw new Error("The preview world has an email draft");
  return email;
})();
const INVITE = (() => {
  const invite = WAITING.find((card) => card.kind === "calendar.change");
  if (!invite) throw new Error("The preview world has an invite");
  return invite;
})();

function windowOf(height: number) {
  vi.stubGlobal("matchMedia", (query: string) => {
    const max = /max-height: (\d+)px/.exec(query);
    return {
      matches: max ? height <= Number(max[1]) : false,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    };
  });
}

afterEach(() => vi.unstubAllGlobals());

/** One card that failed with nothing gone (it stops Atlas: Now), and a Finding on Home's Today. */
function world(engine: FakeEngine, { invite = false } = {}) {
  const stuck = {
    ...structuredClone(EMAIL),
    id: "card-stuck",
    summary: "Email to sam@globex.com: Pricing",
    proposed_at: Date.now() / 1000 - 600,
    status: "failed" as const,
    problem: "Gmail said the address bounced.",
    stuck: true,
  };
  engine.cards.set(stuck.id, stuck);
  if (invite)
    engine.cards.set("card-invite", {
      ...structuredClone(INVITE),
      id: "card-invite",
      summary: "Invite priya@acme.com: Intro call",
      proposed_at: Date.now() / 1000 - 300,
    });
  routineRun(engine, "wingtip-run", "Hiring signals", {
    title: "Wingtip is hiring 40 sales reps", // allow-word: rep
    communication: "Wingtip's careers page lists 40 sales roles.",
    scheduled_at: Date.now() / 1000 - 120,
  });
}

const stopping = () => screen.findByRole("region", { name: "Stopping Atlas" });
const finding = () =>
  screen.findByRole("button", { name: actOf("Wingtip is hiring 40 sales reps") }); // allow-word: rep

it("W1: a short Home's list, shut by Escape, stays shut when a Today row is opened", async () => {
  windowOf(800);
  const engine = new FakeEngine();
  world(engine);
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  const held = await stopping();
  await user.click(await within(held).findByRole("button", { name: /^Email to sam/ }));
  const card = await within(held).findByRole("region", { name: /^Email to sam/ });
  act(() => card.focus());
  await user.keyboard("{Escape}");
  await waitFor(() => expect(held.querySelector("[data-need]")).toBeNull());

  await user.click(await finding());
  await waitFor(() => expect(document.querySelector("li[data-card]")).not.toBeNull());
  // The Finding holds the light; the shut list draws nothing open, and one black key at most.
  expect(held.querySelector("[data-need]")).toBeNull();
  expect(document.querySelectorAll(".dotlight").length).toBeLessThanOrEqual(1);
  await user.keyboard("{Escape}");
  await waitFor(() => expect(document.querySelector("li[data-card]")).toBeNull());
  expect(held.querySelector("[data-need]")).toBeNull();
});

it("W1: a short Home never opens its list when the light moves to a Today row before any close", async () => {
  windowOf(800);
  const engine = new FakeEngine();
  world(engine);
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  const held = await stopping();
  await within(held).findByRole("button", { name: /^Email to sam/ });
  await user.click(await finding());
  await waitFor(() => expect(document.querySelector("li[data-card]")).not.toBeNull());
  expect(held.querySelector("[data-need]")).toBeNull();
});

it("W3: closing a Today card on Needs you redraws the arrival card, lit, focus on the closed row", async () => {
  windowOf(900);
  const engine = new FakeEngine();
  world(engine, { invite: true });
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, /^Needs you/);
  const now = await screen.findByRole("region", { name: /^Email to sam/ });
  await waitFor(() => expect(now.closest(".dotlight")).not.toBeNull());
  // Its first lighting breathes.
  expect(now.closest(".dotlight")).not.toHaveClass("dotlight-held");
  const row = await screen.findByRole("button", { name: /^Invite priya/ });
  await user.click(row);
  const invite = await screen.findByRole("region", { name: /^Invite priya/ });
  act(() => invite.focus());
  await user.keyboard("{Escape}");
  // Back on arrival: the stuck card open and lit again, held; the keyboard on the row it closed.
  const again = await screen.findByRole("region", { name: /^Email to sam/ });
  await waitFor(() => expect(again.closest(".dotlight")).not.toBeNull());
  expect($held.get()).toBe("card-stuck");
  // Come back to, it is drawn held, with no breath (cross-check change 4).
  expect(again.closest(".dotlight")).toHaveClass("dotlight-held");
  await waitFor(() => expect(document.activeElement).toHaveAccessibleName(/^Invite priya/));
  expect(document.querySelectorAll(".dotlight")).toHaveLength(1);
});

it("Rule A.5: closing the arrival card itself leaves it a row on Needs you", async () => {
  windowOf(900);
  const engine = new FakeEngine();
  world(engine, { invite: true });
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, /^Needs you/);
  const now = await screen.findByRole("region", { name: /^Email to sam/ });
  act(() => now.focus());
  await user.keyboard("{Escape}");
  await waitFor(() => expect(document.querySelector("main [data-need]")).toBeNull());
  expect(document.querySelectorAll(".dotlight")).toHaveLength(0);
});

it("A tall Home folds its Now card while a Finding is open, and lights it again, held, after", async () => {
  windowOf(900);
  const engine = new FakeEngine();
  world(engine);
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  const held = await stopping();
  const card = await within(held).findByRole("region", { name: /^Email to sam/ });
  await waitFor(() => expect(card.closest(".dotlight")).not.toBeNull());
  await user.click(await finding());
  await waitFor(() => expect(document.querySelector("li[data-card]")).not.toBeNull());
  expect(held.querySelector("[data-need]")).toBeNull();
  expect(document.querySelectorAll(".dotlight")).toHaveLength(1);
  await user.keyboard("{Escape}");
  const back = await within(held).findByRole("region", { name: /^Email to sam/ });
  await waitFor(() => expect(back.closest(".dotlight")).not.toBeNull());
  expect($held.get()).toBe("card-stuck");
  expect(document.querySelectorAll(".dotlight")).toHaveLength(1);
});
