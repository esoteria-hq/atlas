// R70: one lost connection is one blocker. The engine raises its own card for the loss (the one
// notice for every run waiting on it); a post whose send failed through that connection is held
// under it, one indent in, never counted as a stop. Every count says one.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { openMainWindow, openAccountMenu, railTo } from "./open-main-window";

const ACCOUNT = "dana@northwind.io";

const POST: ApprovalCard = {
  ...structuredClone(PRICING_DRAFT),
  id: "card-post",
  kind: "slack.send",
  account: ACCOUNT,
  place: "approvals",
  summary: "Slack to #deals: Globex renewal note",
  heading: "Post in #deals",
  status: "failed",
  stuck: true,
  problem: "Slack isn't connected any more.",
  email: null,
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
    text: "Globex renewal: terms sent to Marcus.",
    markup: "Globex renewal: terms sent to Marcus.",
    warnings: [],
  },
};

/** A run with Slack lost, its own Stuck card, the failed post, and two drafts waiting today. */
function lostSlack({ blocker = true } = {}) {
  const engine = new FakeEngine();
  const slack = engine.connectSlack(ACCOUNT, "Dana", {
    name: "Northwind",
    address: "northwind.slack.com",
  });
  engine.lose(slack.id, "Slack no longer accepts Atlas's sign-in.");
  if (blocker)
    atlasWork(
      engine,
      "slack-lost",
      {
        title: "Slack stopped letting Atlas in",
        origin: { kind: "connection", id: slack.id },
        stuck_reason: "Slack no longer accepts Atlas's sign-in.",
        stuck_fix: "connect",
        stuck_connector: "slack",
        stuck_need: "Connect Slack so Atlas can carry on with this work.",
      },
      { status: "waiting", wait_reason: "connect" },
    );
  engine.cards.set(POST.id, structuredClone(POST));
  for (const id of ["one", "two"])
    engine.cards.set(id, {
      ...structuredClone(PRICING_DRAFT),
      id,
      place: "approvals",
      proposed_at: Date.now() / 1000,
    });
  return engine;
}

const rail = async () => screen.findByRole("navigation", { name: "Atlas" });

describe("one lost connection is one blocker", () => {
  it("Needs you says 1 thing, Now · 1, and the post is one held row under the blocker", async () => {
    const page = await openMainWindow({ engine: lostSlack() });
    await railTo(page.user, /^Needs you/);
    const line = await screen.findByText(/^Atlas is stopped on/);
    expect(line.closest("p")).toHaveTextContent(
      /^Atlas is stopped on 1 thing\. 2 more are ready for your yes\./,
    );
    const now = await screen.findByRole("region", { name: "Now" });
    expect(now.querySelector("[data-section-label]")).toHaveTextContent(
      /Now.*Atlas is stopped.*1$/,
    );
    const held = await within(now).findByRole("button", {
      name: "Post in #deals, didn't send, held until Slack is reconnected",
    });
    expect(held).toHaveTextContent(/^Post in #deals.*Didn't send$/);
    expect(held.closest("li")).toHaveClass("pl-9");
    // Its kind's own mark, never the pause mark.
    expect(held.querySelector("[data-icon='pause'], .icon-pause")).toBeNull();
    // The kind's words stay in the rows' descriptions, never drawn.
    const drawn = screen
      .queryAllByText(/Needs you to unblock|Its yes didn't go/)
      .filter((each) => !each.closest("[hidden]"));
    expect(drawn).toEqual([]);
    // The rail: one badge, on Needs you; Connectors keeps its words for a screen reader only.
    const nav = await rail();
    expect(
      within(nav).getByRole("button", { name: "Needs you, 1 stopping Atlas, 3 in all" }),
    ).toBeVisible();
    const menu = await openAccountMenu(page.user);
    const connectors = within(menu).getByRole("menuitem", { name: /^Connectors, 1 needs you$/ });
    expect(connectors.querySelector("[data-rail-badge]")).toBeNull();
    await page.user.keyboard("{Escape}");
    // The top bar does not say the loss on Needs you; the card does.
    expect(screen.queryByRole("status", { name: "Atlas's health" })).toBeNull();
  });

  it("Home lists the blocker alone under an ink Stopping Atlas, and All counts once", async () => {
    const page = await openMainWindow({ engine: lostSlack() });
    await railTo(page.user, "Home");
    const stopping = await screen.findByRole("region", { name: "Stopping Atlas" });
    expect(within(stopping).queryByText("Post in #deals")).toBeNull();
    expect(within(stopping).getByRole("button", { name: /^All 3/ })).toBeVisible();
    const label = within(stopping).getByText("Stopping Atlas");
    expect(label.parentElement).toHaveClass("text-ink", "font-medium");
    expect(label.parentElement?.querySelector("svg")).not.toBeNull();
    expect(await screen.findByText("Atlas is stopped on 1 thing.")).toBeVisible();
    // R80: Home's Stopping Atlas lists the loss with its key, so the top bar does not say it too.
    expect(screen.queryByRole("status", { name: "Atlas's health" })).toBeNull();
    // On a page that does not list it, the top bar says it, and its key names the app where the
    // words give way.
    await railTo(page.user, "Calendar");
    const line = await screen.findByRole("status", { name: "Atlas's health" });
    expect(line).toHaveTextContent("Atlas lost access to Slack.");
    const key = within(line).getByRole("button", { name: "Reconnect Slack" });
    expect(key).toHaveAttribute("title", "Atlas lost access to Slack.");
    // The app's name is in the key, drawn under 1100 px only (live, MEASURE-R5).
    expect(key).toHaveTextContent(/^Reconnect Slack$/);
    expect(key.querySelector("span")).toHaveClass("hidden", "max-[1099px]:inline");
    // Connectors says the loss in its line and on its tile: not in the top bar (R80).
    await railTo(page.user, /^Connectors/);
    await screen.findByRole("heading", { level: 1, name: /^Connectors/ });
    expect(screen.queryByRole("status", { name: "Atlas's health" })).toBeNull();
  });

  it("Home draws the top bar's line again once the blocker is set aside, and the model's line first (R80)", async () => {
    const page = await openMainWindow({ engine: lostSlack({ blocker: false }) });
    await railTo(page.user, "Home");
    expect(await screen.findByRole("status", { name: "Atlas's health" })).toHaveTextContent(
      "Atlas lost access to Slack.",
    );
    cleanup();
    const off = lostSlack();
    off.modelProblem = { problem: "Atlas can't reach its AI model", since: 1, fix: "ours" };
    const again = await openMainWindow({ engine: off });
    await railTo(again.user, "Home");
    await screen.findByRole("region", { name: "Stopping Atlas" });
    expect(await screen.findByRole("status", { name: "Atlas's health" })).toHaveTextContent(
      /AI model/,
    );
  });

  it("with the blocker set aside, the post stands in Now of its own and Connectors badges", async () => {
    const page = await openMainWindow({ engine: lostSlack({ blocker: false }) });
    await railTo(page.user, /^Needs you/);
    const now = await screen.findByRole("region", { name: "Now" });
    expect(now.querySelector("[data-section-label]")).toHaveTextContent(/1$/);
    expect(
      within(now).queryByRole("button", { name: /held until Slack is reconnected/ }),
    ).toBeNull();
    const menu = await openAccountMenu(page.user);
    const connectors = within(menu).getByRole("menuitem", { name: /^Connectors, 1/ });
    expect(connectors.querySelector("[data-rail-badge]")).toHaveTextContent("1");
  });

  it("with 700 approvals and a list that answers late, Needs you says nothing until it has both reads (R92)", async () => {
    const engine = lostSlack();
    // The stress profile: 697 settled cards beside the failed post and two drafts.
    for (let i = 0; i < 697; i++)
      engine.cards.set(`done-${i}`, {
        ...structuredClone(PRICING_DRAFT),
        id: `done-${i}`,
        place: "approvals",
        status: i % 2 ? "sent" : "dismissed",
        proposed_at: Date.now() / 1000 - 3000 - i,
      });
    expect(engine.cards.size).toBe(700);
    const list = engine.handlers["approval.list"];
    const late: (() => void)[] = [];
    engine.handlers["approval.list"] = (params, exchange) => {
      if (params.set_aside) return list(params, exchange);
      list(params, { ...exchange, answer: (answer) => late.push(() => exchange.answer(answer)) });
    };
    const page = await openMainWindow({ engine });
    await railTo(page.user, /^Needs you/);
    await waitFor(() => expect(late.length).toBeGreaterThan(0));
    // The work list is in, the approval list is not: no count, no lit card, no rows.
    expect(screen.queryByText(/^Atlas is stopped on/)).toBeNull();
    expect(screen.queryByRole("region", { name: "Now" })).toBeNull();
    expect(document.querySelector("main .dotlight")).toBeNull();
    await act(async () => {
      for (const answer of late.splice(0)) answer();
    });
    const line = await screen.findByText(/^Atlas is stopped on/);
    expect(line.closest("p")).toHaveTextContent(
      /^Atlas is stopped on 1 thing\. 2 more are ready for your yes\./,
    );
    const now = await screen.findByRole("region", { name: "Now" });
    expect(
      await within(now).findByRole("button", {
        name: "Post in #deals, didn't send, held until Slack is reconnected",
      }),
    ).toBeVisible();
  });

  it("by keyboard Needs you prints one invitation: the lit card's, else the page's (R82)", async () => {
    const page = await openMainWindow({ engine: lostSlack() });
    await railTo(page.user, /^Needs you/);
    const now = await screen.findByRole("region", { name: "Now" });
    const cue = () => screen.getByText("“Show me the next one”").closest("div");
    const drawn = () =>
      [...document.querySelectorAll("[data-card-say]")].length +
      (cue()?.closest(".hidden") ? 0 : 1);
    // Arrival: the stopped card is lit and prints its words; the page's cue gives way.
    await waitFor(() => expect(document.querySelector("[data-card-say]")).not.toBeNull());
    expect(drawn()).toBe(1);
    // Escape inside the card: it is a row again, and the page's cue is the one.
    const inCard = now.querySelector<HTMLElement>("[data-need] section");
    inCard?.focus();
    await page.user.keyboard("{Escape}");
    await waitFor(() => expect(document.querySelector("[data-card-say]")).toBeNull());
    expect(drawn()).toBe(1);
    // Return on its row: the card's words again, and only them.
    const row = now.querySelector<HTMLElement>("[data-need-row^='work:']");
    expect(row).not.toBeNull();
    row?.focus();
    await page.user.keyboard("{Enter}");
    await waitFor(() => expect(document.querySelector("[data-card-say]")).not.toBeNull());
    expect(drawn()).toBe(1);
  });

  it("the lit card's light is its focus mark, and its Details share the foot with its words (R83)", async () => {
    const page = await openMainWindow({ engine: lostSlack() });
    await railTo(page.user, /^Needs you/);
    const card = await screen.findByRole("region", { name: "Slack stopped letting Atlas in" });
    await waitFor(() => expect(card.closest(".dotlight")).not.toBeNull());
    // No outline round a lit card that holds focus, except under forced colours or more contrast.
    expect(card).toHaveClass(
      "focus-visible:outline-none",
      "forced-colors:focus-visible:outline-2",
      "contrast-more:focus-visible:outline-2",
    );
    // Details sits at the foot's left on the cue's line, not on a line of its own.
    const details = within(card).getByRole("button", { name: "Details" });
    const say = card.querySelector("[data-card-say]");
    const foot = details.closest(".flex-wrap.justify-between");
    expect(foot).not.toBeNull();
    expect(foot?.contains(say)).toBe(true);
    // Its folded words open over the keys.
    await page.user.click(details);
    expect(within(card).getByText("Slack no longer accepts Atlas's sign-in.")).toBeVisible();
  });
});
