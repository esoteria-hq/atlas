// A draft that cannot go says so before the yes: Reconnect is its main key, and no yes is drawn or
// heard.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { UNDO_MS } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { openMainWindow, railTo, cardOf, reachAtlas } from "./open-main-window";
import { engineDoes, messageBox, wait } from "./open-session";

const ACCOUNT = "dana@northwind.io";

const POST: ApprovalCard = {
  ...structuredClone(PRICING_DRAFT),
  id: "card-post",
  kind: "slack.send",
  account: ACCOUNT,
  place: "approvals",
  summary: "Slack to #deals: Acme pilot update",
  heading: "Post in #deals",
  status: "pending",
  yes_word: "Post",
  no_word: "Discard",
  proposed_at: Date.now() / 1000,
  body: {
    kind: "slack.send",
    slack: {
      workspace: "Northwind",
      workspace_address: "northwind.slack.com",
      destination: {
        channel_id: "C0DEALS",
        label: "#deals",
        kind: "channel",
        shared: false,
        members: 6,
      },
      thread: null,
      text: "Acme pilot update: kickoff held.",
      markup: "Acme pilot update: kickoff held.",
      warnings: [],
    },
  },
};

function slackRun({ lost }: { lost: boolean }) {
  const engine = new FakeEngine();
  const slack = engine.connectSlack(ACCOUNT, "Dana", {
    name: "Northwind",
    address: "northwind.slack.com",
  });
  if (lost) engine.lose(slack.id, "Slack no longer accepts Atlas's sign-in.");
  engine.cards.set(POST.id, structuredClone(POST));
  return engine;
}

async function openPost(lost: boolean) {
  const engine = slackRun({ lost });
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const card = await screen.findByRole("region", { name: cardOf(POST.summary) });
  return { engine, page, card };
}

afterEach(() => void vi.useRealTimers());

const keysOf = (card: HTMLElement) =>
  within(card)
    .getAllByRole("button")
    .filter((key) => key.closest("[data-card] .flex-wrap"))
    .map((key) => key.textContent?.trim());

describe("a draft whose connection is lost", () => {
  it("offers Reconnect Slack as its last key, no Post key and no Post word", async () => {
    const { card } = await openPost(true);
    const main = card.querySelectorAll("[data-main-key]");
    expect(main).toHaveLength(1);
    expect(main[0]).toHaveTextContent("Reconnect Slack");
    expect(within(card).queryByRole("button", { name: "Post" })).toBeNull();
    expect(within(card).getByRole("button", { name: "Not now" })).toBeVisible();
    expect(within(card).getByRole("button", { name: "Discard" })).toBeVisible();
    const words = keysOf(card);
    expect(words.at(-1)).toBe("Reconnect Slack");
    expect(card.querySelector("[data-card-say]")?.textContent ?? "").not.toContain("“Post”");
    expect(main[0]?.querySelectorAll("svg")).toHaveLength(1);
    for (const field of card.querySelectorAll("textarea")) expect(field).toHaveClass("resize-none");
    expect(card.querySelectorAll("[data-card-say]")).toHaveLength(1);
    expect(card.querySelector("[data-card-say]")?.textContent).toMatch(/and say“Reconnect Slack”/);
  });

  it("hears no spoken Post and gives no yes on Command-Return", async () => {
    const { engine, page, card } = await openPost(true);
    expect(await page.say("post")).toMatchObject({
      kind: "refused",
      notice: "Reconnect Slack first.",
    });
    within(card).getByRole("button", { name: "Not now" }).focus();
    await page.user.keyboard("{Meta>}{Enter}{/Meta}");
    await waitFor(() =>
      expect(engine.requests.filter((request) => request.method === "approval.decide")).toEqual([]),
    );
  });

  it("Reconnect Slack opens Slack on Connectors", async () => {
    const { page, card } = await openPost(true);
    await page.user.click(within(card).getByRole("button", { name: "Reconnect Slack" }));
    expect(await screen.findByRole("dialog", { name: /Slack/ })).toBeVisible();
  });

  it.each([
    [true, "draws no Needs approval menu while Atlas is locked out"],
    [false, "draws its Needs approval menu with the connection on"],
  ])("a draft (lost %s) %s", async (lost) => {
    const engine = slackRun({ lost });
    engine.cards.set(POST.id, { ...structuredClone(POST), draft_mode: "draft" });
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const card = await screen.findByRole("region", { name: cardOf(POST.summary) });
    await within(card).findByRole("button", { name: lost ? "Reconnect Slack" : "Post" });
    const menu = within(card).queryByRole("button", { name: /Needs approval/ });
    if (lost) expect(menu).toBeNull();
    else expect(menu).not.toBeNull();
  });

  it("in a chat keeps its Post key, but never prints or hears its Post", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const engine = slackRun({ lost: true });
    engine.cards.delete(POST.id);
    const page = await openMainWindow({ engine });
    reachAtlas();
    await page.user.type(messageBox(), "Tell #deals about Acme{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      run.proposeCard("call-1", {
        ...structuredClone(POST),
        place: "chat",
        session_id: run.sessionId,
      });
      run.complete("It waits for your Post.");
    });
    const card = await screen.findByRole("region", { name: cardOf(POST.summary) });
    await page.user.click(card);
    await waitFor(() => expect(document.querySelector(".dotlight")?.contains(card)).toBe(true));

    expect(within(card).getByRole("button", { name: "Post" })).toBeVisible();
    expect(card.querySelector("[data-card-say]")?.textContent ?? "").not.toContain("“Post”");
    expect(await page.say("post")).toMatchObject({
      kind: "refused",
      notice: "Reconnect Slack first.",
    });
    for (const words of ["post", "post it", "go ahead and post it"]) {
      engine.reader.fits(words, "Post");
      expect((await page.say(words)).kind).not.toBe("acted");
    }
    await wait(UNDO_MS);
    expect(engine.requests.filter((request) => request.method === "approval.decide")).toEqual([]);
  });

  it("with the connection on, its own Post key and word are back", async () => {
    const { card } = await openPost(false);
    const main = card.querySelectorAll("[data-main-key]");
    expect(main).toHaveLength(1);
    expect(main[0]).toHaveTextContent("Post");
  });
});
