// Settings › What Atlas brings you.
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { FakeSettings } from "./fake-settings";
import { openMainWindow, settingsTo } from "./open-main-window";

const CI = "The user leaves CI failure mail from GitHub alone.";
const ACME = "The user answers Acme's procurement mail the same day.";

function seeded(): FakeEngine {
  const engine = new FakeEngine();
  Object.assign(engine.bringing.page, {
    standing_checks: [{ check: "Watch for any charge over $100", area: null }],
    preferences: ["You want nothing about newsletters."],
    lessons: [
      {
        section: "bring_less",
        words: CI,
        shown: "You leave CI failure mail from GitHub alone.",
        record: "5 seen, 0 acted on, since Nov 3",
        worded_by_user: false,
      },
      {
        section: "keep_bringing",
        words: ACME,
        shown: "You answer Acme's procurement mail the same day.",
        record: "4 seen, 4 acted on, since Nov 5",
        worded_by_user: false,
      },
    ],
    week: { brought: 12, seen: 9, acted_on: 4, dismissed: 0 },
  });
  return engine;
}

async function openBringing(engine: FakeEngine) {
  const page = await openMainWindow({ engine, sources: new FakeSettings().sources });
  const section = await settingsTo(page.user, "What Atlas brings you");
  await within(section).findByRole("radiogroup", { name: "How much Atlas brings" });
  return { ...page, section };
}

const part = (section: HTMLElement, name: string) => within(section).getByRole("region", { name });

const keysOf = (engine: FakeEngine, method: string) =>
  engine.requestKeys.sent.filter((each) => each.method === method).map((each) => each.key);

describe("Settings › What Atlas brings you", () => {
  it("shows its parts in order", async () => {
    const { section } = await openBringing(seeded());

    expect(
      within(section)
        .getAllByRole("heading", { level: 3 })
        .map((heading) => heading.textContent),
    ).toEqual([
      "How much Atlas brings",
      "Dollar estimates",
      "Automated alerts",
      "When Atlas may write to you",
      "What Atlas watches for you",
      "What you told Atlas",
      "What Atlas noticed",
      "This week",
      "Event filter",
      "Real-time webhooks",
    ]);
    expect(
      within(part(section, "This week")).getByText(
        "Atlas brought 12 cards; you saw 9 and acted on 4.",
      ),
    ).toBeVisible();
  });

  it("toggling Dollar estimates sends bringing.set_card_valuation under a request key", async () => {
    const engine = seeded();
    const { user, section } = await openBringing(engine);
    const toggle = within(part(section, "Dollar estimates")).getByRole("switch", {
      name: "Estimate dollar impact on cards",
    });
    expect(toggle).toHaveAttribute("aria-checked", "true");
    await user.click(toggle);
    await waitFor(() => expect(toggle).toHaveAttribute("aria-checked", "false"));
    expect(engine.bringing.changes).toEqual([
      { method: "bringing.set_card_valuation", params: { enabled: false } },
    ]);
    expect(keysOf(engine, "bringing.set_card_valuation")).toHaveLength(1);
  });

  it("toggling Automated alerts sends bringing.set_automated_alerts under a request key", async () => {
    const engine = seeded();
    const { user, section } = await openBringing(engine);
    const toggle = within(part(section, "Automated alerts")).getByRole("switch", {
      name: "Wake on automated problem alerts",
    });
    expect(toggle).toHaveAttribute("aria-checked", "false");
    await user.click(toggle);
    await waitFor(() => expect(toggle).toHaveAttribute("aria-checked", "true"));
    expect(engine.bringing.changes).toEqual([
      { method: "bringing.set_automated_alerts", params: { enabled: true } },
    ]);
    expect(keysOf(engine, "bringing.set_automated_alerts")).toHaveLength(1);
  });

  it("choosing Quiet sends the level under a request key", async () => {
    const engine = seeded();
    const { user, section } = await openBringing(engine);

    const quiet = within(section).getByRole("radio", { name: /^Quiet/ });
    expect(within(section).getByRole("radio", { name: /^Balanced/ })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    await user.click(quiet);

    await waitFor(() => expect(quiet).toHaveAttribute("aria-checked", "true"));
    expect(engine.bringing.changes).toEqual([
      { method: "bringing.set_level", params: { level: "quiet" } },
    ]);
    expect(keysOf(engine, "bringing.set_level")).toHaveLength(1);
  });

  it("takes one change at a time: a press while a change lands does nothing", async () => {
    const engine = seeded();
    const setLevel = engine.handlers["bringing.set_level"];
    let land = () => {};
    engine.handlers["bringing.set_level"] = (params, exchange) => {
      land = () => setLevel(params, exchange);
    };
    const { user, section } = await openBringing(engine);
    const quiet = within(section).getByRole("radio", { name: /^Quiet/ });
    const eager = within(section).getByRole("radio", { name: /^Eager/ });
    const removeCheck = within(part(section, "What Atlas watches for you")).getByRole("button", {
      name: "Remove Watch for any charge over $100",
    });
    const sent = () =>
      engine.requests.filter(
        (request) => request.method.startsWith("bringing.") && request.method !== "bringing.read",
      ).length;

    await user.click(quiet);
    await waitFor(() => expect(sent()).toBe(1));
    await user.click(eager);
    await user.click(removeCheck);
    expect(sent()).toBe(1);

    act(() => land());
    await waitFor(() => expect(quiet).toHaveAttribute("aria-checked", "true"));
    await user.click(removeCheck);
    await waitFor(() =>
      expect(engine.bringing.changes.map((change) => change.method)).toEqual([
        "bringing.set_level",
        "bringing.remove_check",
      ]),
    );
  });

  it("saves the hours and the number together", async () => {
    const engine = seeded();
    const { user, section } = await openBringing(engine);
    const writing = part(section, "When Atlas may write to you");
    expect(within(writing).getByText("No hours set")).toBeVisible();
    expect(within(writing).queryByText("Any hour now")).toBeNull();

    await user.type(within(writing).getByLabelText("From"), "09:00");
    await user.type(within(writing).getByLabelText("Until"), "18:00");
    const number = within(writing).getByRole("spinbutton", { name: "Notifications a day" });
    await user.clear(number);
    await user.type(number, "4");
    await user.click(within(writing).getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(engine.bringing.changes).toEqual([
        {
          method: "bringing.set_writing_first",
          params: { hours: { start: "09:00", end: "18:00" }, notifications_a_day: 4 },
        },
      ]),
    );
    expect(keysOf(engine, "bringing.set_writing_first")).toHaveLength(1);
    expect(
      await within(writing).findByText("Your number. Past it, cards arrive quietly."),
    ).toBeVisible();
  });

  it("adds and removes a standing check", async () => {
    const engine = seeded();
    const { user, section } = await openBringing(engine);
    const checks = part(section, "What Atlas watches for you");

    await user.type(
      within(checks).getByRole("textbox", { name: "Something to watch for" }),
      "Tell me if Acme goes quiet",
    );
    await user.click(within(checks).getByRole("button", { name: "Add" }));
    await within(checks).findByText("Tell me if Acme goes quiet");
    await user.click(
      within(checks).getByRole("button", { name: "Remove Watch for any charge over $100" }),
    );

    await waitFor(() =>
      expect(within(checks).queryByText("Watch for any charge over $100")).toBeNull(),
    );
    expect(engine.bringing.changes).toEqual([
      { method: "bringing.add_check", params: { check: "Tell me if Acme goes quiet" } },
      { method: "bringing.remove_check", params: { check: "Watch for any charge over $100" } },
    ]);
    expect(keysOf(engine, "bringing.add_check")).toHaveLength(1);
    expect(keysOf(engine, "bringing.remove_check")).toHaveLength(1);
  });

  it("lists an area's check under its area, and Remove takes out that area's", async () => {
    const engine = seeded();
    engine.bringing.page.standing_checks.push({
      check: "Watch Fieldline's pricing page",
      area: "marketing",
    });
    const { user, section } = await openBringing(engine);
    const checks = part(section, "What Atlas watches for you");

    const row = (await within(checks).findByText("Watch Fieldline's pricing page")).closest("li");
    expect(row).toHaveTextContent("Marketing");
    const plain = within(checks).getByText("Watch for any charge over $100").closest("li");
    expect(plain).not.toHaveTextContent("Marketing");
    await user.click(
      within(checks).getByRole("button", {
        name: "Remove Watch Fieldline's pricing page, in Marketing",
      }),
    );

    await waitFor(() =>
      expect(within(checks).queryByText("Watch Fieldline's pricing page")).toBeNull(),
    );
    expect(engine.bringing.changes).toEqual([
      {
        method: "bringing.remove_check",
        params: { check: "Watch Fieldline's pricing page", area: "marketing" },
      },
    ]);
  });

  it("shows what Atlas noticed with its record, and Correct sends the user's words", async () => {
    const engine = seeded();
    const { user, section } = await openBringing(engine);
    const noticed = part(section, "What Atlas noticed");

    expect(
      within(noticed).getByText("Bring less or quietly (5 seen, 0 acted on, since Nov 3)"),
    ).toBeVisible();
    await user.click(
      within(noticed).getByRole("button", {
        name: "Correct You leave CI failure mail from GitHub alone.",
      }),
    );
    const box = within(noticed).getByRole("textbox", {
      name: "What Atlas noticed, in your words",
    });
    await user.clear(box);
    await user.type(box, "You leave CI mail alone unless it blocks a deal.");
    await user.click(within(noticed).getByRole("button", { name: "Save" }));

    await within(noticed).findByText("You leave CI mail alone unless it blocks a deal.");
    expect(engine.bringing.changes).toEqual([
      {
        method: "bringing.correct_lesson",
        params: { line: CI, words: "You leave CI mail alone unless it blocks a deal." },
      },
    ]);
    expect(keysOf(engine, "bringing.correct_lesson")).toHaveLength(1);
  });

  it("Remove takes a line out, and Undo in This week sends the change back", async () => {
    const engine = seeded();
    const { user, section } = await openBringing(engine);

    await user.click(
      within(part(section, "What Atlas noticed")).getByRole("button", {
        name: "Remove You answer Acme's procurement mail the same day.",
      }),
    );
    const week = part(section, "This week");
    const undo = await within(week).findByRole("button", {
      name: "Undo You answer Acme's procurement mail the same day.",
    });
    expect(within(week).getByText(/^You removed this/)).toBeVisible();
    await user.click(undo);

    await waitFor(() =>
      expect(engine.bringing.changes.map((each) => each.method)).toEqual([
        "bringing.remove_lesson",
        "bringing.undo",
      ]),
    );
    expect(engine.bringing.changes[0]?.params).toEqual({ line: ACME });
    expect(keysOf(engine, "bringing.remove_lesson")).toHaveLength(1);
    expect(keysOf(engine, "bringing.undo")).toHaveLength(1);
  });

  it("says each empty part in plain words", async () => {
    const { section } = await openBringing(new FakeEngine());

    expect(
      within(part(section, "What Atlas noticed")).getByText(
        "Atlas hasn't noticed anything yet. It looks once a week at what you do with its cards.",
      ),
    ).toBeVisible();
    expect(
      within(part(section, "What you told Atlas")).getByText(
        "You haven't told Atlas what to bring or skip yet.",
      ),
    ).toBeVisible();
    const checks = part(section, "What Atlas watches for you");
    expect(within(checks).getByText("Nothing yet.")).toBeVisible();
    expect(within(checks).getByText("Atlas looks for each one every hour")).toBeVisible();
    const week = part(section, "This week");
    expect(
      within(week).getByText("Atlas brought you no cards of its own this week."),
    ).toBeVisible();
    expect(within(week).getByText("Nothing Atlas noticed changed this week.")).toBeVisible();
    expect(
      within(part(section, "When Atlas may write to you")).getByText(
        "Atlas's default for your level. Past it, cards arrive quietly.",
      ),
    ).toBeVisible();
    expect(section).not.toHaveTextContent(/LESSONS|HEARTBEAT|MEMORY\.md/);
  });

  it("links to What Atlas knows to change what the user told Atlas", async () => {
    const { user, section } = await openBringing(seeded());

    await user.click(
      within(part(section, "What you told Atlas")).getByRole("button", {
        name: "Change in What Atlas knows",
      }),
    );

    expect(await screen.findByRole("heading", { name: "What Atlas knows" })).toBeVisible();
  });

  it("changes the ambient event filter under a request key", async () => {
    const engine = seeded();
    const { user, section } = await openBringing(engine);

    const filter = part(section, "Event filter");
    const offRadio = within(filter).getByRole("radio", { name: /^Off/ });
    await user.click(offRadio);

    await waitFor(() => expect(offRadio).toHaveAttribute("aria-checked", "true"));
    expect(engine.bringing.changes).toEqual([
      { method: "bringing.set_decision", params: { provider: "off" } },
    ]);
    expect(keysOf(engine, "bringing.set_decision")).toHaveLength(1);
  });

  it("saves and clears self-hosted relay webhooks, and hides the section when hosted", async () => {
    const engine = seeded();
    const { user, section } = await openBringing(engine);

    const webhooks = part(section, "Real-time webhooks");
    await user.selectOptions(within(webhooks).getByLabelText("Webhook delivery mode"), "relay");
    await user.type(
      within(webhooks).getByLabelText("Relay address"),
      "wss://relay.example.com/ws/relay",
    );
    await user.type(within(webhooks).getByLabelText("Relay token"), "tok-secret-1");
    await user.click(within(webhooks).getByRole("button", { name: "Save webhooks" }));

    await waitFor(() =>
      expect(within(webhooks).getByRole("button", { name: "Clear token" })).toBeVisible(),
    );
    expect(engine.bringing.changes).toEqual([
      {
        method: "bringing.set_webhooks",
        params: {
          mode: "relay",
          public_url: null,
          relay_url: "wss://relay.example.com/ws/relay",
          relay_token: "tok-secret-1",
          clear_relay_token: false,
        },
      },
    ]);
    expect(
      within(webhooks).getByText("Restart Atlas for webhook routing changes to take effect."),
    ).toBeVisible();

    await user.click(within(webhooks).getByRole("button", { name: "Clear token" }));
    await waitFor(() =>
      expect(within(webhooks).queryByRole("button", { name: "Clear token" })).toBeNull(),
    );
  });

  it("hides self-hosted real-time webhooks on hosted Atlas", async () => {
    const engine = seeded();
    engine.bringing.page.webhooks.hosted = true;
    engine.bringing.page.webhooks.effective = "hosted";
    const { section } = await openBringing(engine);

    expect(within(section).queryByRole("region", { name: "Real-time webhooks" })).toBeNull();
  });

  it("keeps the restart notice until Atlas reconnects and reports the saved mode is applied", async () => {
    const engine = seeded();
    const { user, section } = await openBringing(engine);
    const webhooks = within(part(section, "Real-time webhooks"));
    const deliveryMode = webhooks.getByRole("combobox", { name: "Webhook delivery mode" });
    const notice = () =>
      webhooks.queryByText("Restart Atlas for webhook routing changes to take effect.");
    const reads = () => engine.requests.filter(({ method }) => method === "bringing.read").length;

    await user.selectOptions(deliveryMode, "off");
    await user.click(webhooks.getByRole("button", { name: "Save webhooks" }));
    await waitFor(() => expect(notice()).toBeVisible());
    expect(deliveryMode).toHaveDisplayValue("Polling only");

    const beforeDrop = reads();
    const reconnect = engine.holdOpening();
    await act(async () => engine.drop());
    expect(notice()).toBeVisible();
    expect(reads()).toBe(beforeDrop);
    await act(async () => reconnect());
    await waitFor(() => expect(reads()).toBe(beforeDrop + 1));
    expect(notice()).toBeVisible();

    await user.selectOptions(deliveryMode, "auto");
    const letOpen = engine.holdOpening();
    await act(async () => engine.restart());
    expect(notice()).toBeVisible();

    engine.bringing.page.webhooks.restart_needed = false;
    await act(async () => letOpen());
    await waitFor(() => expect(notice()).not.toBeInTheDocument());
    expect(deliveryMode).toHaveDisplayValue("Automatic");
    expect(engine.bringing.changes).toHaveLength(1);

    await settingsTo(user, "Account");
    const reopened = await settingsTo(user, "What Atlas brings you");
    expect(
      within(reopened).getByRole("combobox", { name: "Webhook delivery mode" }),
    ).toHaveDisplayValue("Polling only");
  });
});
