// A provider's key sheet in Settings: what Atlas does with the provider, where the user makes a
// key, a masked box for it, Save checking it with the provider, and Test and Remove key once one is
// saved. A refused key stays in its box to fix.
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { KeySheet, type KeySheetProps } from "../../src/renderer/app/settings/key-sheet";

const KEY = "sk-proj-a1b2c3d4e5f6";

function open(
  overrides: Omit<Partial<KeySheetProps>, "keysAt"> & { keysAt?: string | undefined } = {},
) {
  const { keysAt, ...rest } = overrides;
  const resolvedKeysAt = "keysAt" in overrides ? keysAt : "https://platform.openai.com/api-keys";
  const props: KeySheetProps = {
    provider: "OpenAI",
    does: "Atlas sends what you say to OpenAI, which bills your account.",
    ...(resolvedKeysAt !== undefined ? { keysAt: resolvedKeysAt } : {}),
    saved: false,
    onSave: vi.fn(() => Promise.resolve({ works: true, said: "OpenAI took your key." })),
    onTest: vi.fn(() => Promise.resolve({ works: true, said: "Your key works." })),
    onRemove: vi.fn(() => Promise.resolve()),
    onClose: vi.fn(),
    ...rest,
  };
  const user = userEvent.setup();
  render(<KeySheet {...props} />);
  const sheet = within(screen.getByRole("dialog", { name: props.title ?? "OpenAI key" }));
  return { user, sheet, props };
}

describe("a provider's key sheet", () => {
  it("says what Atlas does with the provider, links to where keys are made, and masks the key", () => {
    const { sheet } = open();
    expect(
      sheet.getByText("Atlas sends what you say to OpenAI, which bills your account."),
    ).toBeVisible();
    const link = sheet.getByRole("link", { name: /platform\.openai\.com/ });
    expect(link).toHaveAttribute("href", "https://platform.openai.com/api-keys");
    expect(link).toHaveAttribute("target", "_blank");
    const box = sheet.getByLabelText("OpenAI key");
    expect(box).toHaveAttribute("type", "password");
    expect(box).toHaveAttribute("autocomplete", "off");
    expect(sheet.getByRole("button", { name: "Save" })).toBeDisabled();
    expect(sheet.queryByRole("button", { name: "Test" })).toBeNull();
    expect(sheet.queryByRole("button", { name: "Remove key" })).toBeNull();
  });

  it("saves the key typed and closes once the provider takes it", async () => {
    const { user, sheet, props } = open();
    await user.type(sheet.getByLabelText("OpenAI key"), KEY);
    await user.click(sheet.getByRole("button", { name: "Save" }));
    expect(props.onSave).toHaveBeenCalledWith(KEY);
    expect(props.onClose).toHaveBeenCalledOnce();
  });

  it("says why a key was refused and keeps it in the box to fix", async () => {
    const { user, sheet, props } = open({
      onSave: () => Promise.resolve({ works: false, said: "OpenAI says that key is not valid." }),
    });
    await user.type(sheet.getByLabelText("OpenAI key"), KEY);
    await user.click(sheet.getByRole("button", { name: "Save" }));
    expect(await sheet.findByRole("alert")).toHaveTextContent("OpenAI says that key is not valid.");
    expect(sheet.getByLabelText("OpenAI key")).toHaveValue(KEY);
    expect(props.onClose).not.toHaveBeenCalled();
  });

  it("says nothing changed when the save itself fails", async () => {
    const { user, sheet } = open({ onSave: () => Promise.reject(new Error("socket closed")) });
    await user.type(sheet.getByLabelText("OpenAI key"), KEY);
    await user.click(sheet.getByRole("button", { name: "Save" }));
    expect(await sheet.findByRole("alert")).toHaveTextContent(
      "Atlas could not save that. Nothing changed.",
    );
    expect(sheet.getByLabelText("OpenAI key")).toHaveValue(KEY);
  });

  it("tests a saved key and says what the provider found", async () => {
    const { user, sheet, props } = open({
      saved: true,
      onTest: vi.fn(() =>
        Promise.resolve({ works: false, said: "OpenAI says the key ran out of credit." }),
      ),
    });
    await user.click(sheet.getByRole("button", { name: "Test" }));
    expect(props.onTest).toHaveBeenCalledOnce();
    expect(await sheet.findByText("OpenAI says the key ran out of credit.")).toBeVisible();
  });

  it("removes a saved key and closes", async () => {
    const { user, sheet, props } = open({ saved: true });
    await user.click(sheet.getByRole("button", { name: "Remove key" }));
    expect(props.onRemove).toHaveBeenCalledOnce();
    expect(props.onClose).toHaveBeenCalledOnce();
  });

  it("stays open saying nothing changed when Remove key fails", async () => {
    const { user, sheet, props } = open({
      saved: true,
      onRemove: () => Promise.reject(new Error("socket closed")),
    });
    await user.click(sheet.getByRole("button", { name: "Remove key" }));
    expect(await sheet.findByRole("alert")).toHaveTextContent(
      "Atlas could not save that. Nothing changed.",
    );
    expect(props.onClose).not.toHaveBeenCalled();
  });

  it("tests a key typed before it is saved, when the page can", async () => {
    const { user, sheet, props } = open({ testsTyped: true });
    expect(sheet.queryByRole("button", { name: "Test" })).toBeNull();
    await user.type(sheet.getByLabelText("OpenAI key"), KEY);
    await user.click(sheet.getByRole("button", { name: "Test" }));
    expect(props.onTest).toHaveBeenCalledWith(KEY);
    expect(await sheet.findByText("Your key works.")).toBeVisible();
    expect(sheet.getByLabelText("OpenAI key")).toHaveValue(KEY);
  });

  it("holds the page's own fields above the key, and saves with no key when one is optional", async () => {
    const {
      user,
      sheet: dialog,
      props,
    } = open({
      title: "My own model",
      keyLabel: "Key",
      keysAt: undefined,
      note: "Only if your server asks for one.",
      keyOptional: true,
      checking: "Checking your model server…",
      children: <input aria-label="Address" defaultValue="http://localhost:11434" />,
      onSave: vi.fn(() => new Promise<never>(() => {})),
    });
    expect(dialog.getByLabelText("Address")).toHaveValue("http://localhost:11434");
    expect(dialog.getByText("Only if your server asks for one.")).toBeVisible();
    expect(dialog.queryByRole("link")).toBeNull();
    await user.click(dialog.getByRole("button", { name: "Save" }));
    expect(props.onSave).toHaveBeenCalledWith("");
    expect(dialog.getByRole("button", { name: "Checking your model server…" })).toBeDisabled();
  });

  it("keeps Save off until the page's own fields are ready", () => {
    const { sheet } = open({ keyOptional: true, ready: false });
    expect(sheet.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("sets a command in a refusal as code", async () => {
    const { user, sheet } = open({
      onSave: () => Promise.resolve({ works: false, said: "Run `ollama pull qwen3:4b` first." }),
    });
    await user.type(sheet.getByLabelText("OpenAI key"), KEY);
    await user.click(sheet.getByRole("button", { name: "Save" }));
    const alert = await sheet.findByRole("alert");
    expect(within(alert).getByText("ollama pull qwen3:4b", { selector: "code" })).toBeVisible();
  });

  it("names Remove as the page asks", async () => {
    const { user, sheet, props } = open({ saved: true, removeLabel: "Remove" });
    await user.click(sheet.getByRole("button", { name: "Remove" }));
    expect(props.onRemove).toHaveBeenCalledOnce();
    expect(props.onClose).toHaveBeenCalledOnce();
  });
});
