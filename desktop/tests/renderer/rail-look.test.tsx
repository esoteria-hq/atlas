// The rail draws the app's one icon family, at one weight.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

const rail = () => screen.getByRole("navigation", { name: "Atlas" });
const icons = (box: Element) =>
  [...box.querySelectorAll("svg[data-icon]")].map((icon) => icon.getAttribute("data-icon"));
const offGrid = (box: Element) =>
  [...box.querySelectorAll("svg[data-icon]")].filter(
    (icon) => icon.getAttribute("viewBox") !== "0 0 20 20",
  );

describe("the rail's look", () => {
  it("draws Search, the pages, the Work row and the account row in one family", async () => {
    await openMainWindow({ engine: new FakeEngine() });
    const pages = rail().querySelector("[data-rail-pages]");
    if (!pages) throw new Error("no rail pages");
    expect(icons(pages)).toEqual([
      "home",
      "yes",
      "cal",
      "work",
      "chev",
      "people",
      "layers",
      "repeat",
      "puzzle",
    ]);
    const search = within(rail()).getByRole("button", { name: "Search or ask" });
    const fold = within(rail()).getByRole("button", { name: "Collapse sidebar" });
    const account = within(rail()).getByRole("button", { name: /account and settings/ });
    const newChat = within(rail()).getByRole("button", { name: "Start a new chat" });
    for (const row of [search, fold, account, newChat]) expect(offGrid(row)).toEqual([]);
    expect(icons(newChat)).toEqual(["plus"]);
  });

  it.each([
    ["darwin", "⌘K"],
    ["win32", "Ctrl K"],
    ["linux", "Ctrl K"],
  ])("names Search's key as the keyboard prints it on %s: %s", async (platform, key) => {
    await openMainWindow({ engine: new FakeEngine(), platform });
    const search = within(rail()).getByRole("button", { name: "Search or ask" });
    expect(search.querySelector("kbd")).toHaveTextContent(new RegExp(`^${key}$`));
  });

  it("draws the page the user is on with a body to fill, and marks it as here", async () => {
    await openMainWindow({ engine: new FakeEngine() });
    const home = within(rail()).getByRole("button", { name: "Home" });
    expect(home).toHaveAttribute("aria-current", "page");
    expect(home.querySelector("svg[data-icon='home'] .icon-body")).not.toBeNull();
  });

  it("draws the Work menu and the account menu's items in the rail's look", async () => {
    const { user } = await openMainWindow({ engine: new FakeEngine() });
    await user.click(within(rail()).getByRole("button", { name: "Work areas" }));
    const work = await screen.findByRole("menu", { name: "Work areas" });
    expect(work).toHaveAttribute("data-look", "rail");
    expect(icons(work)).toEqual(["work", "sales", "marketing", "finance", "ops", "pen"]);
    await user.keyboard("{Escape}");
    await user.click(within(rail()).getByRole("button", { name: /account and settings/ }));
    const account = await screen.findByRole("menu", { name: "Account and settings" });
    expect(account).toHaveAttribute("data-look", "rail");
    expect(icons(account)).toEqual(["gear", "book", "clock", "chat"]);
    const gearPath = account.querySelector("svg[data-icon='gear'] path")?.getAttribute("d") ?? "";
    expect(gearPath).toMatch(/z$/i);
  });

  it("draws the folded Chats mark and its menu in the rail's look", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    const { user } = await openMainWindow({ engine });
    await within(await screen.findByRole("group", { name: "Chats" })).findByRole("button", {
      name: "Acme",
    });
    await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
    const mark = within(rail()).getByRole("button", { name: /^Chats/ });
    expect(icons(mark)).toEqual(["chat"]);
    await user.click(mark);
    const chats = await screen.findByRole("menu", { name: "Chats" });
    expect(chats).toHaveAttribute("data-look", "rail");
    expect(icons(chats)).toEqual(["plus", "chat"]);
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
