// A provider's key sheet in Settings: what Atlas does with the provider, where the user makes a
// key, a masked box for it, Save checking it with the provider, and Test and Remove key once one is
// saved. A refused key stays in its box to fix.
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { KeySheet, type KeySheetProps } from "../../src/renderer/app/settings/key-sheet";

const KEY = "sk-proj-a1b2c3d4e5f6";

function open(overrides: Partial<KeySheetProps> = {}) {
  const props: KeySheetProps = {
    provider: "OpenAI",
    does: "Atlas sends what you say to OpenAI, which bills your account.",
    keysAt: "https://platform.openai.com/api-keys",
    saved: false,
    onSave: vi.fn(() => Promise.resolve({ works: true, said: "OpenAI took your key." })),
    onTest: vi.fn(() => Promise.resolve({ works: true, said: "Your key works." })),
    onRemove: vi.fn(() => Promise.resolve()),
    onClose: vi.fn(),
    ...overrides,
  };
  const user = userEvent.setup();
  render(<KeySheet {...props} />);
  const sheet = within(screen.getByRole("dialog", { name: "OpenAI key" }));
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
});
