// Settings › Search (web_search.get, .choose, .save_key, .test_key, .remove_key) on a self-hosted
// Atlas: every provider as a card saying whether it searches, reads pages, or both; the free one in
// use until the user sets up another; a key the provider takes kept and its provider in use, one it
// refuses said in its words in the sheet, nothing kept; Test asking again; Remove key going back to
// the free search. A hosted Atlas has no Search page: it searches on its server's keys.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ServerConnection } from "../../src/preload/bridge";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

const ELSEWHERE: ServerConnection = {
  serverUrl: "https://atlas.example.com",
  token: "engine-token",
  selfHosted: true,
};

const EXA_KEY = "exa-the-users-own-key-0123";

async function openSearch(engine = new FakeEngine()) {
  const page = await openMainWindow({ engine, server: ELSEWHERE });
  await railTo(page.user, "Settings");
  await page.user.click(
    within(screen.getByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: "Search",
    }),
  );
  const section = within(await screen.findByRole("region", { name: "Search" }));
  return { ...page, engine, section };
}

const card = (section: ReturnType<typeof within>, name: string) =>
  within(section.getByRole("listitem", { name }));

describe("Settings › Search", () => {
  it("lists every provider with what it does, the free search in use", async () => {
    const { section } = await openSearch();

    const cards = within(await section.findByRole("list", { name: "Web search providers" }));
    expect(cards.getAllByRole("listitem").map((each) => each.getAttribute("aria-current"))).toEqual(
      ["true", null, null, null, null, null],
    );
    const free = card(section, "DuckDuckGo");
    expect(free.getByText("Free")).toBeVisible();
    expect(free.getByText("In use")).toBeVisible();
    expect(card(section, "Brave Search").getByText(/Search only\./)).toBeVisible();
    expect(card(section, "Exa").getByText(/Search and page reading\./)).toBeVisible();
    expect(card(section, "Exa").getByText("Your key")).toBeVisible();
    expect(card(section, "Exa").getByRole("button", { name: "Set up Exa" })).toBeVisible();
  });

  it("keeps a key the provider takes and searches with it", async () => {
    const engine = new FakeEngine();
    engine.webSearch.takes.add(EXA_KEY);
    const { user, section } = await openSearch(engine);

    await user.click(await section.findByRole("button", { name: "Set up Exa" }));
    const sheet = within(screen.getByRole("dialog", { name: "Exa key" }));
    expect(
      sheet.getByText(/Atlas sends your searches and the pages it reads to Exa/),
    ).toBeVisible();
    await user.type(sheet.getByLabelText("Exa key"), EXA_KEY);
    await user.click(sheet.getByRole("button", { name: "Save" }));

    expect(screen.queryByRole("dialog", { name: "Exa key" })).toBeNull();
    expect(await card(section, "Exa").findByText("In use")).toBeVisible();
    expect(engine.webSearch.saved.get("exa")).toBe(EXA_KEY);
    const free = card(section, "DuckDuckGo");
    expect(free.getByRole("button", { name: "Use DuckDuckGo" })).toBeVisible();
    expect(free.queryByRole("button", { name: /Remove/ })).toBeNull();
  });

  it("says why a key was refused, in the sheet, and keeps nothing", async () => {
    const { user, section, engine } = await openSearch();

    await user.click(await section.findByRole("button", { name: "Set up Exa" }));
    const sheet = within(screen.getByRole("dialog", { name: "Exa key" }));
    await user.type(sheet.getByLabelText("Exa key"), "exa-a-wrong-key-0123");
    await user.click(sheet.getByRole("button", { name: "Save" }));

    expect(await sheet.findByRole("alert")).toHaveTextContent(
      "Exa refused this key. Copy it again from https://dashboard.exa.ai/api-keys.",
    );
    expect(engine.webSearch.saved.size).toBe(0);
    expect(engine.webSearch.picked).toBeNull();
  });

  it("tests a saved key again and goes back to the free search once it is removed", async () => {
    const engine = new FakeEngine();
    engine.webSearch.saved.set("exa", EXA_KEY);
    engine.webSearch.picked = "free";
    const { user, section } = await openSearch(engine);

    const exa = card(section, "Exa");
    await user.click(await exa.findByRole("button", { name: "Test Exa key" }));
    expect(await exa.findByText(/Exa refused this key/)).toBeVisible();
    await user.click(exa.getByRole("button", { name: "Remove Exa key" }));

    expect(await card(section, "Exa").findByRole("button", { name: "Set up Exa" })).toBeVisible();
    expect(engine.webSearch.saved.size).toBe(0);
  });

  it("isn't offered on a hosted Atlas", async () => {
    const page = await openMainWindow({ engine: new FakeEngine() });
    await railTo(page.user, "Settings");

    const sections = within(screen.getByRole("navigation", { name: "Settings" }));
    expect(sections.getByRole("button", { name: "Models" })).toBeVisible();
    expect(sections.queryByRole("button", { name: "Search" })).toBeNull();
  });

  it("lets the user replace or remove the active provider's key from Change", async () => {
    const engine = new FakeEngine();
    engine.webSearch.takes.add(EXA_KEY);
    engine.webSearch.saved.set("exa", EXA_KEY);
    engine.webSearch.picked = "exa";
    const { user, section } = await openSearch(engine);

    const exa = card(section, "Exa");
    expect(await exa.findByText("In use")).toBeVisible();
    await user.click(exa.getByRole("button", { name: "Change Exa" }));
    const sheet = within(screen.getByRole("dialog", { name: "Exa key" }));
    await user.click(sheet.getByRole("button", { name: "Remove key" }));

    expect(screen.queryByRole("dialog", { name: "Exa key" })).toBeNull();
    expect(await card(section, "Exa").findByRole("button", { name: "Set up Exa" })).toBeVisible();
    expect(await card(section, "DuckDuckGo").findByText("In use")).toBeVisible();
  });

  it("marks the free search as unsupported when Atlas's browser isn't set up", async () => {
    const engine = new FakeEngine();
    engine.webSearch.browser = false;
    const { section } = await openSearch(engine);

    const free = card(section, "DuckDuckGo");
    expect(await free.findByText("Atlas's browser isn't set up here.")).toBeVisible();
    expect(free.queryByRole("button", { name: "Use DuckDuckGo" })).toBeNull();
  });

  it("shows a connected subscription as in use and lets the user switch to DuckDuckGo and back", async () => {
    const engine = new FakeEngine();
    engine.webSearch.subscription = {
      name: "claude",
      label: "Claude subscription",
      backup: "chatgpt",
      limited: false,
    };
    const { user, section } = await openSearch(engine);

    const sub = card(section, "Claude subscription");
    expect(await sub.findByText("Your plan")).toBeVisible();
    expect(sub.getByText(/Free with your plan, with ChatGPT backup/)).toBeVisible();
    expect(sub.getByText("In use")).toBeVisible();
    expect(section.getByRole("listitem", { name: "Claude subscription" })).toHaveAttribute(
      "aria-current",
      "true",
    );
    expect(sub.queryByRole("button", { name: /Change|Test|Remove/ })).toBeNull();

    await user.click(card(section, "DuckDuckGo").getByRole("button", { name: "Use DuckDuckGo" }));
    expect(await card(section, "DuckDuckGo").findByText("In use")).toBeVisible();
    expect(
      await card(section, "Claude subscription").findByRole("button", {
        name: "Use Claude subscription",
      }),
    ).toBeVisible();

    await user.click(
      card(section, "Claude subscription").getByRole("button", { name: "Use Claude subscription" }),
    );
    expect(await card(section, "Claude subscription").findByText("In use")).toBeVisible();
    expect(engine.webSearch.picked).toBe("subscription");
  });

  it("notes when the subscription is rate-limited and falls back to DuckDuckGo", async () => {
    const engine = new FakeEngine();
    engine.webSearch.subscription = {
      name: "chatgpt",
      label: "ChatGPT subscription",
      backup: null,
      limited: true,
    };
    const { section } = await openSearch(engine);

    const sub = card(section, "ChatGPT subscription");
    expect(await sub.findByText(/At its usage limit for now/)).toBeVisible();
    expect(sub.queryByRole("button", { name: "Use ChatGPT subscription" })).toBeNull();
    expect(await card(section, "DuckDuckGo").findByText("In use")).toBeVisible();
  });
});
