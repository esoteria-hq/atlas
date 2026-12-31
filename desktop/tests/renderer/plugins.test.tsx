// Plugins page: sidebar nav, Teammates templates, filtered Skills, and embedded Connectors.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { connector, FakeConnectors } from "./fake-connectors";
import { FakeEngine } from "./fake-engine";
import { engineSkill } from "./fake-skills";
import { openMainWindow, railTo } from "./open-main-window";

function seededEngine(): FakeEngine {
  const engine = new FakeEngine();
  engine.skills.entries = [
    engineSkill("weekly-board-brief", {
      id: "personal:weekly-board-brief",
      origin: "personal",
      kind: "personal",
      category: null,
      description: "Compile weekly ARR and risk summary.",
      content: "# Weekly board brief\nPull ARR and risks.",
    }),
    engineSkill("account-research", {
      kind: "builtin",
      category: "Business & Research",
      description: "Build dated company and executive briefs.",
      content: "# Account research\nStart with primary evidence.",
    }),
    engineSkill("accessibility-pass", {
      kind: "template",
      category: "Design",
      description: "Audit keyboard flow and contrast.",
      content: "# Accessibility pass\nCheck contrast.",
    }),
    engineSkill("google-docs", {
      connector: "google",
      kind: "connector",
      description: "Author Google Docs.",
    }),
    engineSkill("using-google", {
      connector: "google",
      kind: "connector",
      description: "Google usage guide.",
    }),
    engineSkill("site-airbnb", {
      kind: "internal",
      description: "Airbnb site playbook.",
    }),
    engineSkill("about-atlas", {
      kind: "internal",
      description: "Internal Atlas guide.",
    }),
  ];
  return engine;
}

describe("Plugins page", () => {
  it("opens from the sidebar and lets the user add a specialist teammate template", async () => {
    const engine = seededEngine();
    const { user } = await openMainWindow({ engine });

    await railTo(user, "Plugins");
    expect(await screen.findByRole("heading", { level: 1, name: "Plugins" })).toBeVisible();

    const coachCard = await screen.findByRole("article", { name: "Sales Call Coach" });
    await user.click(coachCard);

    const drawer = await screen.findByRole("dialog", { name: "Sales Call Coach" });
    expect(within(drawer).getByText("Granola")).toBeVisible();
    expect(within(drawer).getByText("Call scorecard")).toBeVisible();
    expect(within(drawer).getByText("Weekly coaching digest")).toBeVisible();
    expect(within(drawer).getByText(/Score every discovery call honestly/)).toBeVisible();

    await user.click(within(drawer).getByRole("button", { name: "Add to team" }));
    const teamRegion = await screen.findByRole("region", { name: /^On your team/ });
    expect(within(teamRegion).getByRole("article", { name: "Sales Call Coach" })).toBeVisible();
  });

  it("shows only user-facing skills, hides connector/internal files, and toggles + creates skills", async () => {
    const engine = seededEngine();
    const { user } = await openMainWindow({ engine });

    await railTo(user, "Plugins");
    await user.click(await screen.findByRole("tab", { name: /^Skills/ }));

    expect(await screen.findByRole("article", { name: "Weekly board brief" })).toBeVisible();
    expect(screen.getByRole("article", { name: "Account research" })).toBeVisible();
    expect(screen.getByRole("article", { name: "Accessibility pass" })).toBeVisible();

    expect(screen.queryByRole("article", { name: "Google docs" })).toBeNull();
    expect(screen.queryByRole("article", { name: "Using google" })).toBeNull();
    expect(screen.queryByRole("article", { name: "Site airbnb" })).toBeNull();
    expect(screen.queryByRole("article", { name: "About atlas" })).toBeNull();

    const toggle = screen.getByRole("switch", { name: "Account research" });
    expect(toggle).toHaveAttribute("aria-checked", "true");
    await user.click(toggle);
    expect(screen.getByRole("switch", { name: "Account research" })).toHaveAttribute(
      "aria-checked",
      "false",
    );

    await user.click(screen.getByRole("article", { name: "Account research" }));
    const drawer = await screen.findByRole("dialog", { name: "Account research" });
    expect(within(drawer).getByText("Start with primary evidence.")).toBeVisible();
    await user.click(within(drawer).getByRole("button", { name: "Done" }));

    await user.click(screen.getByRole("button", { name: "New skill" }));
    const createDialog = await screen.findByRole("dialog", { name: "New skill" });
    await user.type(within(createDialog).getByLabelText("Name"), "Deal brief");
    await user.type(
      within(createDialog).getByLabelText("When to use it"),
      "Summarize active enterprise deals before review.",
    );
    await user.type(within(createDialog).getByLabelText("Instructions"), "List risks first.");
    await user.click(within(createDialog).getByRole("button", { name: "Save skill" }));

    expect(await screen.findByRole("article", { name: "Deal brief" })).toBeVisible();
  });

  it("moves someone added to the team: one card, the count and the keyboard following", async () => {
    const { user } = await openMainWindow({ engine: seededEngine() });
    await railTo(user, "Plugins");
    expect(await screen.findByRole("tab", { name: "Teammates 1" })).toBeVisible();
    await user.click(await screen.findByRole("button", { name: "Add Sales Call Coach to team" }));
    expect(await screen.findByRole("tab", { name: "Teammates 2" })).toBeVisible();
    const card = screen.getByRole("article", { name: "Sales Call Coach" });
    expect(screen.getByRole("region", { name: "On your team" })).toContainElement(card);
    expect(screen.queryByRole("region", { name: "Sales" })).toBeNull();
    await waitFor(() => expect(card).toHaveFocus());
    expect(
      screen.getByRole("button", { name: /^Open chat: Sales Call Coach joined your team/ }),
    ).toBeVisible();
  });

  it("groups skills by the work they do and shows plainly which are off", async () => {
    const engine = seededEngine();
    engine.skills.entries.push(
      engineSkill("prospecting", { category: "Business & Research" }),
      engineSkill("cash-forecast", { category: "Business & Research", enabled: false }),
    );
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Plugins");
    await user.click(await screen.findByRole("tab", { name: /^Skills/ }));
    const groups = within(await screen.findByRole("region", { name: "Skills" }))
      .getAllByRole("heading", { level: 2 })
      .map((one) => one.textContent);
    expect(groups).toEqual(["Your skills · 1", "Sales · 2", "Finance · 1", "Design · 1"]);
    expect(screen.getByRole("article", { name: "Cash forecast" })).toHaveAttribute("data-off");
    expect(screen.getByRole("article", { name: "Prospecting" })).not.toHaveAttribute("data-off");
  });

  it("says nothing it can't know while Atlas doesn't answer", async () => {
    const engine = seededEngine();
    const refuse: (exchange: { refuse(error: { code: number; message: string }): void }) => void = (
      exchange,
    ) => exchange.refuse({ code: -32603, message: "Atlas couldn't answer." });
    engine.handlers["teammate.list"] = (_, exchange) => refuse(exchange);
    engine.handlers["skill.list"] = (_, exchange) => refuse(exchange);
    const { user } = await openMainWindow({
      engine,
      sources: {
        ...new FakeConnectors([]).sources,
        connectors: () => Promise.reject(new Error("down")),
      },
    });
    await railTo(user, "Plugins");
    expect(await screen.findByRole("tab", { name: "Teammates" })).toBeVisible();
    expect(screen.getByRole("tab", { name: "Skills" })).toBeVisible();
    await user.click(screen.getByRole("tab", { name: "Connectors" }));
    expect(
      await screen.findByText("Atlas couldn't read your connectors. Nothing was changed."),
    ).toBeVisible();
    expect(screen.queryByText("Everything Atlas can read is connected.")).toBeNull();
    expect(screen.getAllByRole("button", { name: "Try again" })).toHaveLength(1);
  });

  it("makes one of the user's own from the head of the page", async () => {
    const { user } = await openMainWindow({ engine: seededEngine() });
    await railTo(user, "Plugins");
    await user.click(await screen.findByRole("button", { name: "New teammate" }));
    expect(await screen.findByRole("dialog", { name: "New teammate" })).toBeVisible();
  });

  it("turns a switch at once, before the engine answers, and back when it refuses", async () => {
    const engine = seededEngine();
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Plugins");
    await user.click(await screen.findByRole("tab", { name: /^Skills/ }));
    const toggle = await screen.findByRole("switch", { name: "Account research" });
    let refuse: () => void = () => undefined;
    engine.handlers["skill.enable"] = (_, exchange) => {
      refuse = () => exchange.refuse({ code: -32603, message: "Not now." });
    };
    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-checked", "false");
    refuse();
    await waitFor(() => expect(toggle).toHaveAttribute("aria-checked", "true"));
  });

  it("Space on a skill's row is its switch, and Return opens it", async () => {
    const { user } = await openMainWindow({ engine: seededEngine() });
    await railTo(user, "Plugins");
    await user.click(await screen.findByRole("tab", { name: /^Skills/ }));
    const find = await screen.findByRole("searchbox", { name: "Search skills" });
    await user.type(find, "account{Enter}");
    const dialog = await screen.findByRole("dialog", { name: "Account research" });
    await user.click(within(dialog).getByRole("button", { name: "Done" }));
    await user.click(find);
    await user.keyboard("{ArrowDown}");
    const row = screen.getByRole("article", { name: "Account research" });
    expect(row).toHaveFocus();
    await user.keyboard(" ");
    expect(within(row).getByRole("switch")).toHaveAttribute("aria-checked", "false");
    await user.keyboard("{Enter}");
    expect(await screen.findByRole("dialog", { name: "Account research" })).toBeVisible();
  });

  it("a switch drawn down the column sets the ones it passes the same, with one Undo", async () => {
    const { user } = await openMainWindow({ engine: seededEngine() });
    await railTo(user, "Plugins");
    await user.click(await screen.findByRole("tab", { name: /^Skills/ }));
    const names = ["Weekly board brief", "Account research", "Accessibility pass"];
    const first = await screen.findByRole("switch", { name: "Weekly board brief" });
    const isOn = () =>
      names.map((name) => screen.getByRole("switch", { name }).getAttribute("aria-checked"));
    const under = document.elementFromPoint;
    try {
      fireEvent.pointerDown(first, { button: 0 });
      for (const name of names) {
        document.elementFromPoint = () => screen.getByRole("switch", { name });
        fireEvent.pointerMove(window);
      }
      fireEvent.pointerUp(window);
    } finally {
      document.elementFromPoint = under;
    }
    await waitFor(() => expect(isOn()).toEqual(["false", "false", "false"]));
    await user.click(await screen.findByRole("button", { name: /^Undo: 3 skills turned off/ }));
    await waitFor(() => expect(isOn()).toEqual(["true", "true", "true"]));
  });

  it("tells the user once that a switch can be drawn over others", async () => {
    const { user } = await openMainWindow({ engine: seededEngine() });
    await railTo(user, "Plugins");
    await user.click(await screen.findByRole("tab", { name: /^Skills/ }));
    await user.click(await screen.findByRole("switch", { name: "Account research" }));
    expect(screen.getByText("Drag to set several")).toBeInTheDocument();
    fireEvent.pointerOver(screen.getByRole("switch", { name: "Weekly board brief" }));
    expect(screen.queryByText("Drag to set several")).toBeNull();
    await user.click(screen.getByRole("switch", { name: "Weekly board brief" }));
    expect(screen.queryByText("Drag to set several")).toBeNull();
  });

  it("holds a window's main key back until what it needs is filled in", async () => {
    const { user } = await openMainWindow({ engine: seededEngine() });
    await railTo(user, "Plugins");
    await user.click(await screen.findByRole("button", { name: "New teammate" }));
    const add = screen.getByRole("button", { name: "Add teammate" });
    expect(add).toBeDisabled();
    await user.type(screen.getByRole("textbox", { name: "Name" }), "Ops");
    expect(add).toBeEnabled();
    // Escape leaves the field and stays in the window, where the next one closes it.
    await user.keyboard("{Escape}");
    expect(screen.getByRole("dialog", { name: "New teammate" })).toHaveFocus();
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    await user.click(await screen.findByRole("tab", { name: /^Skills/ }));
    await user.click(await screen.findByRole("button", { name: "New skill" }));
    const save = screen.getByRole("button", { name: "Save skill" });
    await user.type(screen.getByRole("textbox", { name: "Name" }), "Deal brief");
    expect(save).toBeDisabled();
    await user.type(screen.getByRole("textbox", { name: "When to use it" }), "Before a review.");
    expect(save).toBeEnabled();
  });

  it("renders Connectors inside the Plugins Connectors tab", async () => {
    const notion = connector({
      id: "notion",
      name: "Notion",
      shelf: "docs",
      status: "on",
      account: "Esoteria HQ",
      what: "Pages and databases you share.",
    });
    const engine = seededEngine();
    const { user } = await openMainWindow({
      engine,
      sources: new FakeConnectors([notion]).sources,
    });

    await railTo(user, "Plugins");
    await user.click(await screen.findByRole("tab", { name: /^Connectors/ }));

    expect(await screen.findByRole("searchbox", { name: "Search connectors" })).toBeVisible();
    expect(
      within(await screen.findByRole("region", { name: /^Connected/ })).getByRole("article", {
        name: "Notion",
      }),
    ).toBeVisible();
  });
});
