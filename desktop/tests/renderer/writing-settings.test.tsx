import { screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { WritingDraft } from "../../src/shared/writing-preferences";
import { openMainWindow, settingsTo } from "./open-main-window";

const blank = { apps: "", spellings: "" };
const button = (name: string) => screen.getByRole("button", { name });

async function openWriting(platform = "darwin", saved = blank) {
  const writing = {
    read: vi.fn(async () => saved),
    save: vi.fn(async (_draft: WritingDraft): Promise<string | null> => null),
    forget: async () => undefined,
  };
  const { user } = await openMainWindow({ platform, bridge: { writing } });
  await settingsTo(user, "Voice & keys");
  await screen.findByRole("heading", { level: 3, name: "Shortcuts" });
  return { user, writing };
}

it("keeps Dictate literal until the user saves apps, with focus on the first field", async () => {
  const { user, writing } = await openWriting();
  const choose = await screen.findByRole("button", { name: "Choose apps" });
  expect(choose.closest("li")).toHaveTextContent(/Off/);
  await user.click(choose);
  const apps = screen.getByRole("textbox", { name: "Apps" });
  expect(apps).toHaveFocus();
  await user.keyboard("Notes{Enter}Mail");
  await user.tab();
  expect(screen.getByRole("textbox", { name: "Custom spellings" })).toHaveFocus();
  await user.keyboard("atlas labs => Atlas Labs");
  await user.tab();
  expect(button("Cancel")).toHaveFocus();
  await user.tab();
  expect(button("Save")).toHaveFocus();
  await user.keyboard("{Enter}");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(writing.save).toHaveBeenCalledWith({
    apps: "Notes\nMail",
    spellings: "atlas labs => Atlas Labs",
  });
  expect(button("Edit").closest("li")).toHaveTextContent("2 apps");
  await user.click(button("Edit"));
  expect(screen.getByLabelText("Apps")).toHaveValue("Notes\nMail");
  await user.clear(screen.getByLabelText("Apps"));
  await user.click(button("Save"));
  expect(await screen.findByRole("button", { name: "Choose apps" })).toHaveFocus();
  expect(writing.save).toHaveBeenLastCalledWith({
    apps: "",
    spellings: "atlas labs => Atlas Labs",
  });
});

it("keeps a refused draft editable and discards it with Cancel", async () => {
  const { user, writing } = await openWriting("darwin", { apps: "Notes", spellings: "" });
  const edit = await screen.findByRole("button", { name: "Edit" });
  await user.click(edit);
  const modal = within(screen.getByRole("dialog", { name: "Polish dictation" }));
  writing.save.mockResolvedValueOnce("List each app once.");
  await user.type(modal.getByLabelText("Apps"), "{Enter}Notes");
  await user.click(modal.getByRole("button", { name: "Save" }));
  expect(await modal.findByRole("alert")).toHaveTextContent("List each app once.");
  expect(modal.getByLabelText("Apps")).toHaveValue("Notes\nNotes");
  await user.click(button("Cancel"));
  await user.click(edit);
  expect(screen.getByLabelText("Apps")).toHaveValue("Notes");
  expect(writing.save).toHaveBeenCalledTimes(1);
});

it("doesn't read or offer the setting on another platform", async () => {
  const { writing } = await openWriting("win32");
  expect(screen.queryByText("Polish dictation")).toBeNull();
  expect(writing.read).not.toHaveBeenCalled();
});
