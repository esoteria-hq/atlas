// The doors to the areas (FIX-SPEC-R6 S18): ⌘K finds each drawn area by its label and its other
// names, and what a test proves Atlas does there by its title, under "Atlas does".
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { rankRows, type PaletteRow } from "../../src/renderer/app/shell/palette-rows";
import { AREAS } from "../../src/renderer/app/work/areas";
import { FakeEngine } from "./fake-engine";
import { engineSkill } from "./fake-skills";
import { publish } from "./make-world";
import { openMainWindow } from "./open-main-window";

const palette = () => screen.getByRole("dialog", { name: "Search" });
const results = () => within(palette()).getByRole("listbox", { name: "Results" });

function engineWithSkills() {
  const engine = new FakeEngine();
  engine.skills.entries = AREAS.flatMap((area) => area.starters.map((s) => engineSkill(s.skill)));
  return engine;
}

async function search(engine: FakeEngine, words: string) {
  const opened = await openMainWindow({ engine });
  await opened.user.keyboard("{Meta>}k{/Meta}");
  await opened.user.type(within(palette()).getByRole("combobox", { name: "Search" }), words);
  return opened;
}

describe("⌘K and the areas", () => {
  it.each([
    ["outreach", "Sales"],
    ["invoices", "Finance"],
    ["creative", "Make"],
    ["ads", "Marketing"],
    ["vendors", "Operations"],
  ])("finds %s as %s, first", async (words, label) => {
    await search(new FakeEngine(), words);
    await waitFor(() =>
      expect(within(results()).getAllByRole("option")[0]).toHaveTextContent(label),
    );
  });

  it("finds a starter by its title and starts it", async () => {
    const engine = engineWithSkills();
    const { user } = await search(engine, "battlecard");
    const option = await within(results()).findByRole("option", { name: /A battlecard/ });
    await user.click(option);
    expect(await screen.findByRole("textbox", { name: "Message Atlas" })).toHaveValue(
      "Make me a battlecard for when we go up against ",
    );
  });

  it("tells Atlas a starter's chat is its area's once the rest of the sentence is sent", async () => {
    const engine = engineWithSkills();
    const { user } = await search(engine, "battlecard");
    await user.click(await within(results()).findByRole("option", { name: /A battlecard/ }));
    await user.type(await screen.findByRole("textbox", { name: "Message Atlas" }), "Globex{Enter}");
    await waitFor(() => expect(engine.calls).toContain("prompt.submit"));
    const created = engine.requests.find(({ method }) => method === "session.create");
    expect(created?.params).toMatchObject({ area: "sales", starter: "competitor-battlecard" });
  });

  it("lists at most five starters", () => {
    const rows: PaletteRow[] = Array.from({ length: 8 }, (_, i) => ({
      key: `starter:${i}`,
      group: "Atlas does",
      label: `Plan ${i}`,
      icon: "sales",
      to: { section: "sales" },
    }));
    expect(rankRows(rows, "plan")).toHaveLength(5);
  });

  it("finds a piece Make holds under Made, and opens it on Make", async () => {
    const engine = new FakeEngine();
    publish(engine, { name: "Q4 pipeline review.pptx", kind: "office" });
    const { user } = await openMainWindow({ engine });
    // Make has not been opened, and nothing was read ahead: ⌘K reads the gallery as it opens.
    await user.keyboard("{Meta>}k{/Meta}");
    await user.type(within(palette()).getByRole("combobox", { name: "Search" }), "pipeline");
    const option = await within(results()).findByRole("option", { name: /Q4 pipeline review/ });
    await user.click(option);
    expect(await screen.findByRole("heading", { level: 1, name: "Make" })).toBeVisible();
  });

  it("shows a piece under Made when the gallery read answers after the words were typed", async () => {
    const engine = new FakeEngine();
    publish(engine, { name: "Q4 pipeline review.pptx", kind: "office" });
    const list = engine.handlers["artifact.list"];
    const held: (() => void)[] = [];
    engine.handlers["artifact.list"] = (params, exchange) => {
      if ("session_id" in params) return list(params, exchange);
      held.push(() => list(params, exchange));
    };
    const { user } = await openMainWindow({ engine });
    await user.keyboard("{Meta>}k{/Meta}");
    await user.type(within(palette()).getByRole("combobox", { name: "Search" }), "pipeline");
    await waitFor(() => expect(held.length).toBeGreaterThan(0));
    expect(within(results()).queryByRole("option", { name: /Q4 pipeline review/ })).toBeNull();
    for (const answer of held) answer();
    expect(
      await within(results()).findByRole("option", { name: /Q4 pipeline review/ }),
    ).toBeVisible();
  });
});
