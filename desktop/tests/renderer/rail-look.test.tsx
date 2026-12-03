// The rail in the sidebar mockup's look (ESO-415): its rows, keys and menus draw the rail's own
// glyphs at a 1.7 stroke, every menu it opens wears the menus' rail look, Home is a house with its
// door, the Work menu is named at its top, and the open rail's chats are their names alone.
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

const rail = () => screen.getByRole("navigation", { name: "Atlas" });
const strokes = (box: Element) =>
  [...box.querySelectorAll("svg[data-icon]")].map(
    (icon) => `${icon.getAttribute("data-icon")} ${icon.getAttribute("stroke-width")}`,
  );
const allRail = (box: Element) =>
  strokes(box).filter((drawn) => !drawn.endsWith(" 1.7") && !drawn.startsWith("pause "));

describe("the rail's look", () => {
  it("draws Search, the pages, the Work row and the account row in the rail's glyphs", async () => {
    await openMainWindow({ engine: new FakeEngine() });
    const pages = rail().querySelector("[data-rail-pages]");
    if (!pages) throw new Error("no rail pages");
    expect(strokes(pages)).toEqual([
      "home 1.7",
      "yes 1.7",
      "work 1.7",
      "chev 1.7",
      "cal 1.7",
      "people 1.7",
      "repeat 1.7",
    ]);
    const search = within(rail()).getByRole("button", { name: "Search or ask" });
    const fold = within(rail()).getByRole("button", { name: "Collapse sidebar" });
    const account = within(rail()).getByRole("button", { name: /account and settings/ });
    const newChat = within(rail()).getByRole("button", { name: "Start a new chat" });
    for (const row of [search, fold, account, newChat]) expect(allRail(row)).toEqual([]);
    expect(strokes(newChat)).toEqual(["plus 1.7"]);
  });

  it("names Search's key as the keyboard prints it: ⌘K on a Mac, Ctrl K on Linux", async () => {
    await openMainWindow({ engine: new FakeEngine(), platform: "darwin" });
    expect(within(rail()).getByRole("button", { name: "Search or ask" })).toHaveTextContent("⌘K");
    cleanup();
    await openMainWindow({ engine: new FakeEngine(), platform: "linux" });
    const search = within(rail()).getByRole("button", { name: "Search or ask" });
    expect(search.querySelector("kbd")).toHaveTextContent(/^Ctrl K$/);
  });

  it("draws Home as a house with its door", async () => {
    await openMainWindow({ engine: new FakeEngine() });
    const home = within(rail()).getByRole("button", { name: "Home" });
    expect(home.querySelector("svg[data-icon='home'] path")).toHaveAttribute(
      "d",
      "M3.5 10.5 12 3.5l8.5 7V20h-5.5v-6h-6v6H3.5z",
    );
  });

  it("draws the Work menu's and the account menu's items in the rail's glyphs and look", async () => {
    const { user } = await openMainWindow({ engine: new FakeEngine() });
    await user.click(within(rail()).getByRole("button", { name: /^Work/ }));
    const work = await screen.findByRole("menu", { name: "Work" });
    expect(work).toHaveAttribute("data-look", "rail");
    expect(work).toHaveTextContent(/^Work/);
    expect(strokes(work)).toEqual([
      "pen 1.7",
      "sales 1.7",
      "marketing 1.7",
      "finance 1.7",
      "ops 1.7",
    ]);
    await user.keyboard("{Escape}");
    await user.click(within(rail()).getByRole("button", { name: /account and settings/ }));
    const account = await screen.findByRole("menu", { name: "Account and settings" });
    expect(account).toHaveAttribute("data-look", "rail");
    expect(strokes(account)).toEqual(["layers 1.7", "plug 1.7", "gear 1.7"]);
  });

  it("draws the folded Chats mark and its menu in the rail's glyphs and look", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    const { user } = await openMainWindow({ engine });
    await within(await screen.findByRole("group", { name: "Chats" })).findByRole("button", {
      name: "Acme",
    });
    await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
    const mark = within(rail()).getByRole("button", { name: /^Chats/ });
    expect(strokes(mark)).toEqual(["chat 1.7"]);
    await user.click(mark);
    const chats = await screen.findByRole("menu", { name: "Chats" });
    expect(chats).toHaveAttribute("data-look", "rail");
    expect(strokes(chats)).toEqual(["plus 1.7", "chat 1.7"]);
  });

  it("lists the open rail's chats as their names alone", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    engine.seed("globex", [["rep", "And Globex?"]], "Globex");
    await openMainWindow({ engine });
    const chats = await screen.findByRole("group", { name: "Chats" });
    await waitFor(() => expect(within(chats).getAllByRole("button")).toHaveLength(2));
    expect(chats.querySelectorAll("svg")).toHaveLength(0);
  });
});
