// An area's starts read from the engine (`can.list`): its pins lead `Start something` in a window
// with no page copy, as on a second Mac; `P` pins through the engine, and a fifth pin is never
// sent; a start is New for 14 days from the day it came to Atlas, until a chat is started with it;
// and while the read fails the table stands in, with nothing pinned or new.
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { NEW_FOR_MS } from "../../src/renderer/app/work/area-starts";
import { areaById } from "../../src/renderer/app/work/areas";
import { engineWith, open } from "./work-fixtures";

const grid = () =>
  within(screen.getByRole("main")).getByRole("list", { name: "What Atlas does here" });
const tiles = () => within(grid()).getAllByRole("button");
const titles = () => tiles().map((tile) => tile.getAttribute("aria-label"));
const tile = (title: string) => within(grid()).getByRole("button", { name: title });
const expandAll = (user: Awaited<ReturnType<typeof open>>["user"]) =>
  user.click(within(screen.getByRole("main")).getByRole("button", { name: /^All \d+$/ }));
const pinMark = (title: string) => tile(title).querySelector("[aria-label='Pinned']");
const newMark = (title: string) => within(tile(title)).queryByText("New");
const DAY_S = 24 * 60 * 60;
const nowS = () => Date.now() / 1000;
const sales = areaById("sales");

describe("the engine's starts on an area page", () => {
  it("leads Start something with the pins the engine keeps, with no page copy", async () => {
    const engine = engineWith();
    engine.starts.pins.set("sales", ["pipeline-analysis", "cold-outreach"]);
    await open(engine, "Sales");
    await waitFor(() =>
      expect(titles().slice(0, 2)).toEqual([
        "Will you hit the quarter",
        "A first email to someone new",
      ]),
    );
    expect(pinMark("Will you hit the quarter")).not.toBeNull();
    expect(pinMark("People to sell to")).toBeNull();
  });

  it("pins with P through the engine", async () => {
    const engine = engineWith();
    const { user } = await open(engine, "Sales");
    await expandAll(user);
    await within(grid()).findByRole("button", { name: "A battlecard" });
    await user.keyboard("{Tab}");
    tile("A battlecard").focus();
    await user.keyboard("p");
    await waitFor(() => expect(engine.starts.pins.get("sales")).toEqual(["competitor-battlecard"]));
    await waitFor(() => expect(titles()[0]).toBe("A battlecard"));
  });

  it("keeps a pin when a read of the starts asked before it answers after it", async () => {
    const engine = engineWith();
    const late: (() => void)[] = [];
    const list = engine.handlers["can.list"];
    engine.handlers["can.list"] = (params, exchange) => {
      const before = engine.starts.list(params.area);
      late.push(() => exchange.answer(before));
    };
    const { user } = await open(engine, "Sales");
    await expandAll(user);
    await within(grid()).findByRole("button", { name: "A battlecard" });
    await waitFor(() => expect(late.length).toBeGreaterThan(0));
    engine.handlers["can.list"] = list;
    await user.keyboard("{Tab}");
    tile("A battlecard").focus();
    await user.keyboard("p");
    await waitFor(() => expect(pinMark("A battlecard")).not.toBeNull());

    act(() => {
      for (const answer of late.splice(0)) answer();
    });

    await new Promise((done) => setTimeout(done, 50));
    expect(pinMark("A battlecard")).not.toBeNull();
    expect(titles()[0]).toBe("A battlecard");
  });

  it("never sends a fifth pin", async () => {
    const engine = engineWith();
    const four = ["prospecting", "account-tiering", "stakeholder-map", "cold-outreach"];
    engine.starts.pins.set("sales", four);
    const { user } = await open(engine, "Sales");
    await waitFor(() => expect(pinMark("Who decides on a deal")).not.toBeNull());
    await expandAll(user);
    await user.keyboard("{Tab}");
    tile("A call written up").focus();
    await user.keyboard("p");
    expect(engine.requests.filter((one) => one.method === "can.pin")).toEqual([]);
    expect(engine.starts.pins.get("sales")).toEqual(four);
  });

  it("marks a start New for 14 days from the day it came, until a chat is started with it", async () => {
    const engine = engineWith();
    engine.starts.addedAt.set("competitor-battlecard", nowS() - DAY_S);
    engine.starts.addedAt.set("pre-call-plan", nowS() - DAY_S);
    engine.starts.lastUsedAt.set("pre-call-plan", nowS() - 60);
    engine.starts.addedAt.set("warm-outreach", nowS() - NEW_FOR_MS / 1000 - DAY_S);
    const { user } = await open(engine, "Sales");
    await waitFor(() => expect(newMark("A battlecard")).not.toBeNull());
    expect(titles()[0]).toBe("A battlecard");
    await expandAll(user);
    expect(newMark("A plan for a call")).toBeNull();
    expect(newMark("A note to someone you know")).toBeNull();
    expect(newMark("People to sell to")).toBeNull();
  });

  it("lists the table's starts while the read fails, nothing pinned or new", async () => {
    const engine = engineWith();
    engine.starts.failing = true;
    engine.starts.pins.set("sales", ["pipeline-analysis"]);
    engine.starts.addedAt.set("competitor-battlecard", nowS() - DAY_S);
    const { user } = await open(engine, "Sales");
    await within(grid()).findByRole("button", { name: "People to sell to" });
    expect(titles()[0]).toBe(sales?.starters[0]?.title);
    await expandAll(user);
    expect(pinMark("Will you hit the quarter")).toBeNull();
    expect(newMark("A battlecard")).toBeNull();
  });

  it("never asks can.list for Make, which has no starters", async () => {
    const engine = engineWith();
    await open(engine, "Sales");
    await within(grid()).findByRole("button", { name: "People to sell to" });
    const asked = engine.requests
      .filter((one) => one.method === "can.list")
      .map((one) => (one.params as { area?: string }).area);
    expect(asked).not.toContain("make");
  });
});
