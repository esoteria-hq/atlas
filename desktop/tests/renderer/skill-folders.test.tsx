// Personal skill folders: file browser, in-app text editor, binary file view, stale-edit conflict,
// and History Roll back inside Plugins -> Skills.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { engineSkill } from "./fake-skills";
import { openMainWindow, railTo } from "./open-main-window";

function seedPersonalSkill(engine: FakeEngine) {
  const id = "personal:outbound-follow-up";
  const skillMd =
    '---\nname: outbound-follow-up\ndescription: "Draft post-call follow-ups."\n---\n\n# Outbound follow-up\n';
  engine.skills.entries = [
    engineSkill("outbound-follow-up", {
      id,
      origin: "personal",
      kind: "personal",
      description: "Draft post-call follow-ups.",
      content: skillMd,
      files: ["SKILL.md", "assets/pricing-tiers.png", "references/rubric.md"],
      file_count: 3,
    }),
  ];
  engine.skills.setSkillFiles(id, {
    "SKILL.md": {
      content: skillMd,
      editable: true,
      sizeBytes: skillMd.length,
      sha256: "aaaa".repeat(16),
    },
    "references/rubric.md": {
      content: "# Rubric\n\nSend within 2 hours.\n",
      editable: true,
      sizeBytes: 31,
      sha256: "bbbb".repeat(16),
    },
    "assets/pricing-tiers.png": {
      content: null,
      editable: false,
      sizeBytes: 1400,
      sha256: "cccc".repeat(16),
    },
  });
  return id;
}

async function openSkillsTab(engine: FakeEngine) {
  const window = await openMainWindow({ engine });
  await railTo(window.user, "Plugins");
  await window.user.click(await screen.findByRole("tab", { name: /^Skills/ }));
  return window;
}

describe("Personal skill folders, editor, and history roll back", () => {
  it("edits a supporting file, shows binary read-only state, and rolls back from History", async () => {
    const engine = new FakeEngine();
    seedPersonalSkill(engine);
    const { user } = await openSkillsTab(engine);

    const card = await screen.findByRole("article", { name: "Outbound follow up" });
    expect(within(card).getByText("Personal · 3 files")).toBeVisible();
    await user.click(card);

    const dialog = await screen.findByRole("dialog", { name: "Outbound follow up" });
    await user.click(within(dialog).getByRole("button", { name: /references\/rubric\.md/ }));

    const editor = await within(dialog).findByRole("textbox", {
      name: "Edit references/rubric.md",
    });
    expect(editor).toHaveValue("# Rubric\n\nSend within 2 hours.\n");

    await user.clear(editor);
    await user.type(editor, "# Rubric\n\nSend within 1 hour.");
    await user.click(within(dialog).getByRole("button", { name: "Save file" }));

    expect(await within(dialog).findByRole("radio", { name: /History\s*1/ })).toBeVisible();

    await user.click(within(dialog).getByRole("button", { name: /assets\/pricing-tiers\.png/ }));
    expect(await within(dialog).findByText("This file can't be edited here.")).toBeVisible();

    await user.click(within(dialog).getByRole("radio", { name: /History/ }));
    expect(await within(dialog).findByText("Updated references/rubric.md")).toBeVisible();

    await user.click(within(dialog).getByRole("button", { name: "Roll back" }));
    const confirm = await screen.findByRole("dialog", { name: "Roll back this skill?" });
    expect(
      within(confirm).getByText(/puts the skill's files back to how they were before this change/i),
    ).toBeVisible();
    await user.click(within(confirm).getByRole("button", { name: "Roll back" }));

    expect(
      await within(dialog).findByText("Rolled back before: Updated references/rubric.md"),
    ).toBeVisible();
    await user.click(within(dialog).getByRole("radio", { name: /Files/ }));
    await user.click(within(dialog).getByRole("button", { name: /references\/rubric\.md/ }));
    const restored = await within(dialog).findByRole("textbox", {
      name: "Edit references/rubric.md",
    });
    expect(restored).toHaveValue("# Rubric\n\nSend within 2 hours.\n");
  });

  it("shows stale conflict notice and reloads the current file when edited elsewhere", async () => {
    const engine = new FakeEngine();
    const id = seedPersonalSkill(engine);
    const { user } = await openSkillsTab(engine);

    await user.click(await screen.findByRole("article", { name: "Outbound follow up" }));
    const dialog = await screen.findByRole("dialog", { name: "Outbound follow up" });

    await user.click(within(dialog).getByRole("button", { name: /references\/rubric\.md/ }));
    const editor = await within(dialog).findByRole("textbox", {
      name: "Edit references/rubric.md",
    });

    const currentFolder = engine.skills.fileContents.get(id);
    expect(currentFolder).toBeDefined();
    if (!currentFolder) return;
    currentFolder["references/rubric.md"] = {
      content: "# Rubric\n\nUpdated from another window.\n",
      editable: true,
      sizeBytes: 39,
      sha256: "dddd".repeat(16),
    };

    await user.type(editor, "\nLocal edit");
    await user.click(within(dialog).getByRole("button", { name: "Save file" }));

    expect(
      await within(dialog).findByText("This file changed while you had it open."),
    ).toBeVisible();
    const saveBtn = within(dialog).getByRole("button", { name: "Save file" });
    expect(saveBtn).toBeDisabled();

    await user.click(within(dialog).getByRole("button", { name: "Load the current file" }));
    expect(editor).toHaveValue("# Rubric\n\nUpdated from another window.\n");
  });
});
