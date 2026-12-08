// Operations' `Still open` and Marketing's `Going out` (spec stories 24 and 25). `Still open` is a
// table of Atlas's open items as `open_item.list` sends them, in its order: what, whose move, since
// when, and when it is due, each row opening the chat whose work started it. It draws nothing
// until the read answers, with nothing open, and while the read fails, and the page around it
// still draws. `Going out` lists the cards waiting on the user's yes that the engine files under
// marketing, a Buffer post among them.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { type BoardReads, boardShelves, BoardView } from "../../src/renderer/app/work/board";
import { goingOutOf } from "../../src/renderer/app/work/board/GoingOutRows";
import { createNavigator } from "../../src/renderer/store/nav";
import { card, cardNeed, engineWith, open } from "./work-fixtures";
import { draw, emptyReads, NOW, openItem } from "./board-fixtures";
import { openMainWindow, railTo } from "./open-main-window";

const DAY = 86_400;
const SECONDS = NOW / 1000;

const LEASE = openItem("lease", "Office lease renewal", {
  whose_move: "user",
  since: SECONDS - 6 * DAY,
  deadline: SECONDS - DAY,
});
const LAPTOP = openItem("laptop", "New laptop for Priya", {
  people: ["Sam Wu", "Priya Shah"],
  since: SECONDS - 3 * DAY,
  deadline: SECONDS + 4 * DAY,
});
const STANDUP = openItem("standup", "Written standup each morning", {
  whose_move: "atlas",
  since: SECONDS - 600,
  next_check: SECONDS - 60,
});
const VENUE = openItem("venue", "Q1 offsite venue", { whose_move: "none", next_check: null });

const board = (open: BoardReads["open"]) => {
  const reads = emptyReads("operations", { open });
  return (
    <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />
  );
};
const table = () => screen.getByRole("region", { name: /^Still open/ });

describe("Operations' Still open", () => {
  it("draws nothing until the engine answers, or with nothing open", () => {
    expect(boardShelves(emptyReads("operations")).open).toEqual([]);
    const { redraw } = draw(board(null));
    expect(screen.queryByRole("region", { name: /^Still open/ })).toBeNull();
    redraw(board({ items: [], total: 0 }));
    expect(screen.queryByRole("region", { name: /^Still open/ })).toBeNull();
  });

  it("is Operations' alone", () => {
    const open = { items: [LEASE], total: 1 };
    for (const id of ["sales", "marketing", "finance"] as const)
      expect(boardShelves(emptyReads(id, { open })).open).toEqual([]);
  });

  it("says what, whose move, since when and when it is due, in the engine's order", () => {
    draw(board({ items: [LEASE, LAPTOP, STANDUP, VENUE], total: 9 }));
    const rows = [...table().querySelectorAll<HTMLElement>('[data-raw="row"]')];
    expect(rows.map((row) => row.getAttribute("aria-label"))).toEqual([
      "Office lease renewal",
      "New laptop for Priya",
      "Written standup each morning",
      "Q1 offsite venue",
    ]);
    expect(rows[0]).toHaveAccessibleDescription(
      "Waiting on You, Since 6 days, Due Was due yesterday, Atlas looks again tomorrow",
    );
    expect(rows[0]?.querySelector('[data-whose="user"]')).toHaveTextContent("You");
    expect(rows[1]).toHaveTextContent("Sam Wu");
    expect(rows[1]).toHaveTextContent("3 days");
    expect(rows[1]).toHaveAccessibleDescription(/Due Tue Nov 17/);
    // A check already due is today's; an item opened today is `Today`.
    expect(rows[2]).toHaveTextContent("Atlas");
    expect(rows[2]).toHaveAccessibleDescription(
      "Waiting on Atlas, Since Today, Atlas looks again today",
    );
    expect(rows[3]).toHaveAccessibleDescription("Waiting on No one, Since 2 days");
    // Its count is every open item, past the ones read.
    expect(table()).toHaveTextContent(/Still open\s*·?\s*9/);
  });

  it("opens the chat whose work started the item", async () => {
    const user = userEvent.setup();
    const { navigator } = draw(board({ items: [LAPTOP], total: 1 }));
    await user.click(within(table()).getByRole("button", { name: "New laptop for Priya" }));
    expect(navigator.$nav.get()).toMatchObject({ section: "session", id: "chat-laptop" });
  });

  it("draws the engine's answer on Operations' page", async () => {
    const engine = engineWith();
    engine.openItems.items = [LEASE, LAPTOP];
    await open(engine, "Operations");
    const rows = await within(
      await screen.findByRole("region", { name: /^Still open/ }),
    ).findAllByRole("button", { name: /^(Office|New)/ });
    expect(rows).toHaveLength(2);
  });

  it("opens every open item on All, reading past the first page", async () => {
    const engine = engineWith();
    engine.openItems.items = Array.from({ length: 63 }, (_, i) =>
      openItem(`item-${i}`, `Open item ${i + 1}`),
    );
    const { user } = await open(engine, "Operations");
    const shelf = await screen.findByRole("region", { name: /^Still open/ });
    await user.click(within(shelf).getByRole("button", { name: "All 63" }));
    await waitFor(() =>
      expect(within(shelf).getAllByRole("button", { name: /^Open item/ })).toHaveLength(63),
    );
    expect(within(shelf).getByRole("button", { name: "Open item 63" })).toBeVisible();
  });

  it("never lets the page say it has nothing to show above Still open, whole or past its first page", async () => {
    const engine = engineWith();
    engine.openItems.items = Array.from({ length: 63 }, (_, i) =>
      openItem(`item-${i}`, `Open item ${i + 1}`),
    );
    const { user } = await open(engine, "Operations");
    const shelf = await screen.findByRole("region", { name: /^Still open/ });
    expect(screen.queryByText("Atlas has nothing to show here yet.")).toBeNull();
    await user.click(within(shelf).getByRole("button", { name: "All 63" }));
    await waitFor(() =>
      expect(within(shelf).getAllByRole("button", { name: /^Open item/ })).toHaveLength(63),
    );
    expect(screen.queryByText("Atlas has nothing to show here yet.")).toBeNull();
  });

  it("draws nothing while the read fails, and the page still draws", async () => {
    const failing = engineWith();
    failing.openItems.items = [LEASE];
    failing.openItems.refusal = "The engine could not read its open items.";
    await open(failing, "Operations");
    await waitFor(() =>
      expect(failing.requests.some((r) => r.method === "open_item.list")).toBe(true),
    );
    expect(screen.queryByRole("region", { name: /^Still open/ })).toBeNull();
    expect(screen.getByRole("heading", { level: 1, name: "Operations" })).toBeVisible();
  });
});

describe("Marketing's Going out", () => {
  const BUFFER_POST = card("buffer-post", {
    kind: "tool.action",
    summary: "Post to Buffer: the winter launch is live",
    area: "marketing",
  });
  const FAILED_SALES_POST = card("failed-sales-post", {
    kind: "slack.send",
    summary: "Post in #deals",
    area: "sales",
    status: "failed",
    stuck: true,
  });

  it("takes only the cards the engine files under marketing", () => {
    const filed = cardNeed(BUFFER_POST);
    const other = cardNeed(card("c2", { area: "sales" }));
    const none = cardNeed(card("c3"));
    expect(goingOutOf([other, filed, none], "marketing").map((n) => n.key)).toEqual([
      "card:buffer-post",
    ]);
    expect(boardShelves(emptyReads("marketing")).goingOut).toEqual([]);
  });

  it("lists the publishing cards waiting on the user's yes that Needs you doesn't show", async () => {
    const engine = engineWith();
    const posts = ["the winter launch is live", "the spring sale", "a new hire"].map((what, i) =>
      card(`buffer-post-${i}`, {
        kind: "tool.action",
        summary: `Post to Buffer: ${what}`,
        area: "marketing",
      }),
    );
    for (const post of posts) engine.cards.set(post.id, structuredClone(post));
    await open(engine, "Marketing");
    const going = await screen.findByRole("region", { name: /^Going out/ });
    const needs = screen.getByRole("region", { name: /^Needs you/ });
    const names = (region: HTMLElement) =>
      within(region)
        .getAllByRole("button", { name: /^Post to Buffer/ })
        .map((b) => b.textContent);
    const shown = names(needs);
    expect(shown).toHaveLength(2);
    expect(names(going)).toHaveLength(1);
    expect(names(going).filter((name) => shown.includes(name))).toEqual([]);
    expect(screen.queryByText("Atlas has nothing to show here yet.")).toBeNull();
  });

  it("opens each Going out draft in Needs you instead of the failed Sales post", async () => {
    const engine = engineWith();
    const launch = card("launch-post", {
      kind: "slack.send",
      summary: "Post in #launch",
      area: "marketing",
      proposed_at: BUFFER_POST.proposed_at - 1,
    });
    const webinar = {
      ...BUFFER_POST,
      id: "webinar-post",
      summary: "Post to Buffer: webinar sign-ups are open",
      proposed_at: BUFFER_POST.proposed_at - 2,
    };
    const other = {
      ...BUFFER_POST,
      id: "other-post",
      summary: "Post to Buffer: the spring sale",
      proposed_at: BUFFER_POST.proposed_at + 1,
    };
    for (const post of [BUFFER_POST, other, launch, webinar, FAILED_SALES_POST])
      engine.cards.set(post.id, structuredClone(post));

    const { user } = await open(engine, "Marketing");
    for (const post of [launch, webinar]) {
      const going = await screen.findByRole("region", { name: "Going out" });
      await user.click(within(going).getByRole("button", { name: post.summary }));
      const list = await screen.findByRole("region", { name: "What needs you" });
      await waitFor(() =>
        expect(list.querySelector("[data-need]")).toHaveAttribute("data-need", `card:${post.id}`),
      );
      await railTo(user, "Marketing");
    }
    expect(engine.decisions).toHaveLength(0);
  });

  it("leaves Needs you collapsed when the Going out draft is absent", async () => {
    const engine = engineWith();
    engine.cards.set(FAILED_SALES_POST.id, structuredClone(FAILED_SALES_POST));
    createNavigator().go("approvals", { id: "card:missing-draft" });
    await openMainWindow({ engine });
    const list = await screen.findByRole("region", { name: "What needs you" });
    await within(list).findAllByText("Post in #deals");
    expect(list.querySelector("[data-need]")).toBeNull();
    expect(engine.requests).not.toContainEqual(
      expect.objectContaining({ method: "execution.get" }),
    );
  });

  it("leaves out a Marketing card that neither publishes nor sends", async () => {
    const engine = engineWith();
    const posts = ["the winter launch is live", "the spring sale", "a new hire"].map((what, i) =>
      card(`buffer-post-${i}`, {
        kind: "tool.action",
        summary: `Post to Buffer: ${what}`,
        area: "marketing",
      }),
    );
    const review = card("launch-review", {
      kind: "calendar.change",
      summary: "Move the launch review to Friday",
      area: "marketing",
    });
    for (const one of [...posts, review]) engine.cards.set(one.id, structuredClone(one));
    await open(engine, "Marketing");
    const going = await screen.findByRole("region", { name: /^Going out/ });
    const needs = screen.getByRole("region", { name: /^Needs you/ });
    expect(within(needs).queryByRole("button", { name: /^Move the launch review/ })).toBeNull();
    expect(within(going).queryByRole("button", { name: /^Move the launch review/ })).toBeNull();
    expect(within(going).getAllByRole("button", { name: /^Post to Buffer/ })).toHaveLength(1);
  });

  it("draws nothing when Needs you already shows every card going out", async () => {
    const engine = engineWith();
    engine.cards.set(BUFFER_POST.id, structuredClone(BUFFER_POST));
    await open(engine, "Marketing");
    await screen.findByRole("region", { name: /^Needs you/ });
    expect(screen.queryByRole("region", { name: /^Going out/ })).toBeNull();
  });
});
