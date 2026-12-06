// Settings → Auto-review (once Atlas's reach): always
// on, with no switch; Your rules, where the user adds, edits and removes rules, each tagged Allow
// or Ask first, saved as the engine keeps them; what always asks; and where each app's own
// actions are set.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { FakeSettings } from "./fake-settings";
import { openMainWindow, settingsTo, statuses } from "./open-main-window";

async function openAutoReview(engine = new FakeEngine()) {
  const page = await openMainWindow({ engine, sources: new FakeSettings().sources });
  const section = await settingsTo(page.user, "Auto-review");
  await within(section).findByRole("textbox", { name: "New rule" });
  return { ...page, section };
}

const table = () => screen.getByRole("table", { name: "Your rules" });
/** Each rule as its text and its tag. */
const rows = () =>
  within(table())
    .queryAllByRole("row")
    .slice(1)
    .map((row) => {
      const [tag, text] = within(row)
        .getAllByRole("cell")
        .map((cell) => cell.textContent);
      return [text, tag];
    });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 9, 29, 9, 30));
});
afterEach(() => vi.useRealTimers());

describe("Settings → Auto-review", () => {
  it("is always on, with no switch and no rules for a new user, and says Ask first wins", async () => {
    const { section } = await openAutoReview();

    expect(within(section).queryByRole("switch", { name: /Auto/ })).not.toBeInTheDocument();
    expect(within(section).getByText("No rules yet.")).toBeInTheDocument();
    expect(
      within(section).getByText("When an Allow and an Ask first rule both match, Atlas asks."),
    ).toBeInTheDocument();
    expect(within(section).getByRole("textbox", { name: "New rule" })).toHaveAttribute(
      "placeholder",
      "e.g. Allow updating deal stages in HubSpot",
    );
    expect(within(section).queryByRole("region", { name: "Its hands" })).toBeNull();
  });

  // The floor keeps its card whatever a rule says, and an
  // action set to Always allow on its connector skips the check in code, so no rule sees it.
  it("names the whole floor as tags, and points to each app's own actions in Connectors", async () => {
    const { user, section } = await openAutoReview();

    const always = within(section).getByRole("list", { name: "Always asks you" });
    expect(
      within(always)
        .getAllByRole("listitem")
        .map((tag) => tag.textContent),
    ).toEqual([
      "Payments and purchases",
      "Deleting for good",
      "Access changes",
      "Campaigns",
      "Sends to more than 10 people",
      "Attachments and private links",
    ]);
    expect(section).toHaveTextContent(
      "Each app's own actions are in Connectors → the app → Manage. An action set to Always allow there goes without your rules, except a send in a routine, a Wake-up or a chat where Atlas has read what others wrote, such as an email, a web page or a Slack message.",
    );

    await user.click(within(section).getByRole("button", { name: "Connectors" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Connectors" }),
    ).toBeInTheDocument();
  });

  it("orders its parts: your rules, what always asks, texts, then apps on your Mac", async () => {
    const { section } = await openAutoReview();
    await within(section).findByRole("region", { name: "Apps on your Mac" });

    expect(
      within(section)
        .getAllByRole("heading", { level: 3 })
        .map((heading) => heading.textContent),
    ).toEqual(["Your rules", "Always asks you", "Texts", "Apps on your Mac"]);
  });

  it("shows the rules saved before, each tagged with its list", async () => {
    const engine = new FakeEngine();
    engine.autoReview.seed("Send my follow-up emails without asking", "allow_automatically");
    engine.autoReview.seed("Ask first before anything goes to a client", "ask_first", "chat");
    await openAutoReview(engine);

    expect(rows()).toEqual([
      ["Send my follow-up emails without asking", "Allow"],
      ["Ask first before anything goes to a client", "Ask first"],
    ]);
  });

  // The third column holds only Edit and Remove: a heading over them would describe words that
  // aren't there, so it keeps its height with nothing on it and a name only a screen reader hears
  // (ESO-893).
  it("names the actions column for a screen reader, with no heading of its own", async () => {
    const engine = new FakeEngine();
    engine.autoReview.seed("Email Sam without asking", "allow_automatically");
    await openAutoReview(engine);

    const headers = within(table()).getAllByRole("columnheader");
    expect(headers.map((header) => header.textContent)).toEqual(["List", "Rule", "Actions"]);
    const actions = headers[2];
    if (!actions) throw new Error("no actions column");
    expect(actions).toHaveAccessibleName("Actions");
    expect(within(actions).getByText("Actions")).toHaveClass("sr-only");
  });

  // A pasted link has no spaces: unless its words may break anywhere, the row can't wrap, the
  // table runs past the page and every rule's Edit and Remove go off screen (ESO-528). jsdom can't
  // measure layout, so this checks the classes; the real app at 840 wide is the proof.
  it("wraps a long rule inside its row, its tag and buttons beside the first line", async () => {
    const engine = new FakeEngine();
    const link = `https://example.com/${"a1b2c3d4e5".repeat(60)}`;
    engine.autoReview.seed(`Ask first before anything goes to ${link}`, "ask_first");
    await openAutoReview(engine);

    const [row] = within(table()).getAllByRole("row").slice(1);
    if (!row) throw new Error("no rule row");
    const [tag, words, changes] = within(row).getAllByRole("cell");
    expect(words).toHaveClass("[overflow-wrap:anywhere]");
    for (const cell of [tag, words, changes]) expect(cell).toHaveClass("align-top");
  });

  it("adds a rule to the list the user picked, saved from Settings", async () => {
    const engine = new FakeEngine();
    const { user, section } = await openAutoReview(engine);

    await user.type(
      within(section).getByRole("textbox", { name: "New rule" }),
      "Ask first before sending any external email",
    );
    await user.click(within(section).getByRole("radio", { name: "Ask first" }));
    await user.click(within(section).getByRole("button", { name: "Add" }));

    await waitFor(() =>
      expect(rows()).toEqual([["Ask first before sending any external email", "Ask first"]]),
    );
    expect(engine.autoReview.rules).toMatchObject([
      {
        text: "Ask first before sending any external email",
        kind: "ask_first",
        source: "settings",
      },
    ]);
    expect(within(section).getByRole("textbox", { name: "New rule" })).toHaveValue("");
  });

  it("edits a rule's words and moves it to the other list", async () => {
    const engine = new FakeEngine();
    engine.autoReview.seed("Email Sam without asking", "allow_automatically");
    const { user } = await openAutoReview(engine);

    await user.click(within(table()).getByRole("button", { name: "Edit" }));
    const words = within(table()).getByRole("textbox", { name: "Rule" });
    await user.clear(words);
    await user.type(words, "Ask before emailing Sam");
    await user.click(within(table()).getByRole("radio", { name: "Ask first" }));
    await user.click(within(table()).getByRole("button", { name: "Save" }));

    await waitFor(() => expect(rows()).toEqual([["Ask before emailing Sam", "Ask first"]]));
    expect(engine.autoReview.rules).toMatchObject([
      { text: "Ask before emailing Sam", kind: "ask_first" },
    ]);
  });

  it("removes a rule", async () => {
    const engine = new FakeEngine();
    engine.autoReview.seed("Email Sam without asking", "allow_automatically");
    const { user, section } = await openAutoReview(engine);

    await user.click(within(table()).getByRole("button", { name: "Remove" }));

    await waitFor(() => expect(within(section).getByText("No rules yet.")).toBeInTheDocument());
    expect(engine.autoReview.rules).toEqual([]);
  });

  it("a rule the engine couldn't save says so and changes nothing", async () => {
    const engine = new FakeEngine();
    engine.autoReview.refusal = "Disk full";
    const { user, section } = await openAutoReview(engine);

    await user.type(within(section).getByRole("textbox", { name: "New rule" }), "Email Sam");
    await user.click(within(section).getByRole("button", { name: "Add" }));

    await waitFor(() =>
      expect(statuses()).toContain("Atlas could not save that. Nothing changed."),
    );
    expect(within(section).getByText("No rules yet.")).toBeInTheDocument();
    expect(within(section).getByRole("textbox", { name: "New rule" })).toHaveValue("Email Sam");
  });

  it("a rule for a full list shows the engine's reason and keeps the words typed", async () => {
    const engine = new FakeEngine();
    for (let n = 0; n < 20; n += 1)
      engine.autoReview.seed(`Email person${n}@acme.com without asking`, "ask_first");
    const { user, section } = await openAutoReview(engine);

    await user.type(within(section).getByRole("textbox", { name: "New rule" }), "Ask before Sam");
    await user.click(within(section).getByRole("radio", { name: "Ask first" }));
    await user.click(within(section).getByRole("button", { name: "Add" }));

    await waitFor(() =>
      expect(statuses()).toContain(
        "You already have 20 Ask first rules, the most there can be. Remove or reword one first.",
      ),
    );
    expect(engine.autoReview.rules).toHaveLength(20);
    expect(within(section).getByRole("textbox", { name: "New rule" })).toHaveValue(
      "Ask before Sam",
    );
  });
});
