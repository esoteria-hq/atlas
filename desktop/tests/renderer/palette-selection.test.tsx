// ⌘K is one listbox where one row is selected: the row Return takes, told to a
// screen reader by aria-activedescendant, and every row has an id of its own.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { INVITE } from "./approvals-world";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

const palette = () => screen.getByRole("dialog", { name: "Search" });
const results = () => within(palette()).getByRole("listbox", { name: "Results" });
const options = () => within(results()).getAllByRole("option");
const field = () => within(palette()).getByRole("combobox", { name: "Search" });
const selected = () => options().filter((row) => row.getAttribute("aria-selected") === "true");
const selectedWords = () => selected().map((row) => row.textContent);
const raised = (row: HTMLElement) => row.classList.contains("bg-paper");
const saidSelected = () => selected().map((row) => row.id);

async function openPaletteWithWhatWaits() {
  const engine = new FakeEngine();
  engine.cards.set(INVITE.id, structuredClone(INVITE));
  const { user } = await openMainWindow({ engine });
  await user.keyboard("{Meta>}k{/Meta}");
  return user;
}

const INVITE_TITLE = INVITE.row_title || INVITE.heading || INVITE.summary;

describe("⌘K's selection", () => {
  it("says one option is selected, and it is the one Return takes", async () => {
    const user = await openPaletteWithWhatWaits();

    expect(selected()).toHaveLength(1);
    expect(selectedWords()[0]).toContain(INVITE_TITLE);
    expect(saidSelected()).toEqual([field().getAttribute("aria-activedescendant")]);

    await user.type(field(), "updates");
    expect(selectedWords()).toEqual(["Updates↵"]);
    expect(saidSelected()).toEqual([field().getAttribute("aria-activedescendant")]);

    await user.keyboard("{ArrowDown}");
    expect(selectedWords()).toEqual(["Ask Atlas: “updates”New chat"]);
    expect(saidSelected()).toEqual([field().getAttribute("aria-activedescendant")]);
  });

  it("keeps the row saying what waits raised only while it is the active one", async () => {
    const user = await openPaletteWithWhatWaits();

    const needs = within(results()).getByRole("option", { name: new RegExp(INVITE_TITLE) });
    expect(needs).toHaveAttribute("aria-selected", "true");
    expect(raised(needs)).toBe(true);

    await user.keyboard("{ArrowDown}");
    const after = within(results()).getByRole("option", { name: new RegExp(INVITE_TITLE) });
    expect(after).toHaveAttribute("aria-selected", "false");
    expect(raised(after)).toBe(false);
  });

  it("gives every row one id in the empty box, and names one row as the active one", async () => {
    await openPaletteWithWhatWaits();

    const ids = options().map((row) => row.id);
    expect(ids).toEqual([...new Set(ids)]);
    const active = field().getAttribute("aria-activedescendant");
    expect(options().filter((row) => row.id === active)).toHaveLength(1);
    expect(options().filter((row) => row.textContent?.includes(INVITE_TITLE))).toHaveLength(1);
  });
});
