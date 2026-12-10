// The Work page, opened by the rail's Work row: what Work is, one ask box, one `Needs you` across
// the areas with each row naming its area, and a card per business area saying what it does, what
// needs the user there by the area page's own count, three starts and its key to the area's page.
// Its states are the area page's: a failed read of what needs the user, first run, out of reach.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { atlasWork } from "./fake-atlas-work";
import type { FakeEngine } from "./fake-engine";
import { railTo, signIn } from "./open-main-window";
import { goOffline } from "./routines-world";
import { engineWith, open } from "./work-fixtures";

afterEach(() => {
  signIn.verdict = "signed-in";
  vi.useRealTimers();
});

const AREAS = ["Sales", "Marketing", "Finance", "Operations"];
const main = () => screen.getByRole("main");
const rail = () => screen.getByRole("navigation", { name: "Atlas" });
const box = () => within(main()).getByRole("textbox", { name: "Ask Atlas about your work" });
const card = (area: string) => within(main()).getByRole("article", { name: area });
const needsSection = () => within(main()).queryByRole("region", { name: /^Needs you/ });

/** Atlas's own work stopped on HubSpot, which the engine places in Sales. */
function stuckInSales(engine: FakeEngine, ids: readonly string[]) {
  engine.providers = [...engine.providers, "hubspot" as never];
  for (const id of ids)
    atlasWork(
      engine,
      `hubspot-${id}`,
      {
        title: `HubSpot stopped ${id}`,
        needs_you: true,
        stuck: {
          fix: "connect",
          reason: "HubSpot no longer accepts Atlas's sign-in.",
          connector: "hubspot",
        },
        area: "sales",
      },
      { status: "waiting", wait_reason: "connect" },
    );
}

it("with nothing waiting, says what Work is, offers one box and a card per area that opens it", async () => {
  const { user } = await open(engineWith(), "Work");
  expect(
    within(main()).getByText("Sales, marketing, finance, and operations in one place."),
  ).toBeVisible();
  expect(box()).toHaveAttribute(
    "placeholder",
    "Ask about a deal, a campaign, cash or what's still open",
  );
  await waitFor(() =>
    expect(
      within(main())
        .getAllByRole("article")
        .map((one) => one.getAttribute("aria-label")),
    ).toEqual(AREAS),
  );
  expect(card("Sales")).toHaveTextContent("Deals, outreach, and buyer follow-ups.");
  // Uniform Paper & Ink styling: chalk icon seats and medium headings, never black icon boxes.
  expect(card("Sales").querySelector("h3")).toHaveClass("font-medium");
  expect(card("Sales").querySelector("h3")).not.toHaveClass("font-bold");
  expect(card("Sales").querySelector(".bg-ink")).toBeNull();
  // Three starts at most on a card, each what the area page itself offers first.
  expect(
    await within(card("Finance")).findByRole("button", { name: "Cash for the next 13 weeks" }),
  ).toBeVisible();
  for (const area of AREAS) expect(card(area).querySelectorAll("[data-work-start]").length).toBe(3);
  // Nothing waits: no Needs you, no count, and never a sentence saying there is nothing.
  expect(needsSection()).toBeNull();
  expect(card("Sales").querySelector("[data-rail-badge], [data-work-count]")).toBeNull();
  expect(main().textContent).not.toMatch(/nothing/i);
  expect(main().querySelector(".dotlight")).toBeNull();
  for (const area of AREAS) {
    await user.click(within(card(area)).getByRole("button", { name: `Open ${area}` }));
    expect(await screen.findByRole("heading", { level: 1, name: area })).toBeVisible();
    await railTo(user, "Work");
    await screen.findByRole("heading", { level: 1, name: "Work" });
  }
});

it("with things waiting, lists them once across the areas, each naming its area, counted as the area page and the rail count them", async () => {
  const engine = engineWith();
  stuckInSales(engine, ["a", "b"]);
  const { user } = await open(engine, "Work");
  const needs = await waitFor(() => {
    const found = needsSection();
    if (!found) throw new Error("no Needs you yet");
    return found;
  });
  const rows = within(needs).getAllByRole("button", { name: /^HubSpot stopped/ });
  expect(rows).toHaveLength(2);
  for (const row of rows) expect(row).toHaveAccessibleDescription(/^Sales/);
  expect(within(main()).getByText("2 things need you")).toBeVisible();
  expect(within(card("Sales")).getByText("2 need you")).toBeVisible();
  expect(card("Sales").querySelector("[data-work-count]")).toHaveTextContent(/^2$/);
  expect(card("Finance").querySelector("[data-work-count]")).toBeNull();
  // The rail's Work menu counts the area by the same rule.
  await user.click(within(rail()).getByRole("button", { name: /^Work/ }));
  const workMenu = await screen.findByRole("menu", { name: "Work" });
  expect(within(workMenu).getByRole("menuitem", { name: "Sales, 2 need you" })).toBeVisible();
  await user.keyboard("{Escape}");
  expect(main().querySelector(".dotlight")).toBeNull();
  // A row opens its thing on Needs you.
  await user.click(rows[0] as HTMLElement);
  expect(await screen.findByRole("heading", { level: 1, name: "Needs you" })).toBeVisible();
  // On the area's page, the same two.
  await railTo(user, "Work");
  await user.click(
    await within(await screen.findByRole("article", { name: "Sales" })).findByRole("button", {
      name: "Open Sales",
    }),
  );
  await screen.findByRole("heading", { level: 1, name: "Sales" });
  const there = await within(main()).findByRole("region", { name: /^Needs you/ });
  expect(within(there).getAllByRole("button", { name: /^HubSpot stopped/ })).toHaveLength(2);
});

it("says only that the read failed when what needs the user can't be read", async () => {
  const engine = engineWith();
  engine.handlers["execution.list"] = (_params, { refuse }) =>
    refuse({ code: -32603, message: "Temporary read failure." });
  await open(engine, "Work");
  expect(
    await within(main()).findByText("Atlas couldn't read its work. Nothing was changed."),
  ).toBeVisible();
  expect(within(main()).queryByRole("textbox")).toBeNull();
  expect(within(main()).queryByRole("article")).toBeNull();
});

it("keeps Work and its ask box open beside the email offer on first run", async () => {
  const engine = engineWith({ mail: false });
  engine.discovery = { ...engine.discovery, state: "waiting" };
  await open(engine, "Work");
  expect(
    await within(main()).findByText("Connect your email and Atlas starts looking."),
  ).toBeVisible();
  expect(box()).toBeVisible();
  expect(within(main()).getAllByRole("article").length).toBeGreaterThan(0);
});

it("out of reach, the box and the starts wait and the cards stay readable", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = engineWith();
  await open(engine, "Work");
  await waitFor(() => expect(box()).toBeEnabled());
  await goOffline(engine);
  await waitFor(() => expect(box()).toBeDisabled());
  expect(box()).toHaveAttribute("placeholder", "Atlas can't start anything until it's back.");
  const start = within(card("Operations")).getByRole("button", { name: "A time that works" });
  expect(start).toHaveAttribute("aria-disabled", "true");
  expect(within(card("Operations")).getByRole("button", { name: "Open Operations" })).toBeEnabled();
});

it("uses the same uniform ask bar as Home with a plain + attach button and send key on input", async () => {
  const engine = engineWith();
  const { user } = await open(engine, "Work");
  const form = box().closest("form") as HTMLFormElement;
  const attach = await within(form).findByRole("button", { name: "Attach a file" });
  expect(attach).toHaveAttribute("data-variant", "faint");
  expect(attach).toHaveAttribute("data-size", "icon");
  expect(within(form).queryByRole("button", { name: "Start" })).toBeNull();

  await user.type(box(), "Which deals slipped?");
  expect(within(form).getByRole("button", { name: "Start" })).toBeVisible();
});
