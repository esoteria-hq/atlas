// A provider's card in Settings (Speech's local models and cloud services, Search's next): its
// name, what it costs, where what the user says goes, and the one key its state calls for.
import { type BoundFunctions, type queries, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import {
  type ProviderCardProps,
  ProviderCard,
  ProviderList,
} from "../../src/renderer/app/settings/provider-card";

const PARAKEET: ProviderCardProps = {
  name: "Parakeet v2",
  detail: "English",
  cost: "free",
  where: { kind: "this-computer" },
  state: { kind: "download", bytes: 714_000_000 },
};

const OPENAI: ProviderCardProps = {
  name: "OpenAI",
  detail: "gpt-4o-transcribe",
  cost: "your-key",
  where: { kind: "sent", to: "OpenAI" },
  state: { kind: "setup" },
};

function show(props: ProviderCardProps) {
  const user = userEvent.setup();
  render(
    <ProviderList label="Speech models">
      <ProviderCard {...props} />
    </ProviderList>,
  );
  const card = within(screen.getByRole("listitem", { name: props.name }));
  return { user, card };
}

const keys = (card: BoundFunctions<typeof queries>) =>
  card.queryAllByRole("button").map((key) => key.getAttribute("aria-label") ?? key.textContent);

describe("a provider's card", () => {
  it("says a local model is free, runs on this computer, and offers its download with its size", async () => {
    const onDownload = vi.fn();
    const { user, card } = show({ ...PARAKEET, onDownload });
    expect(card.getByText("Free")).toBeVisible();
    expect(card.getByText(/On this computer/)).toBeVisible();
    expect(card.getByText("714 MB")).toBeVisible();
    expect(keys(card)).toEqual(["Download Parakeet v2"]);
    await user.click(card.getByRole("button", { name: "Download Parakeet v2" }));
    expect(onDownload).toHaveBeenCalledOnce();
  });

  it("says a size over a thousand megabytes in gigabytes", () => {
    const { card } = show({ ...PARAKEET, state: { kind: "download", bytes: 1_450_000_000 } });
    expect(card.getByText("1.4 GB")).toBeVisible();
  });

  it("shows a download's progress, and Cancel stops it", async () => {
    const onCancel = vi.fn();
    const { user, card } = show({
      ...PARAKEET,
      state: { kind: "downloading", received: 312_000_000, total: 714_000_000 },
      onCancel,
    });
    const bar = card.getByRole("progressbar", { name: "Downloading Parakeet v2" });
    expect(bar).toHaveAttribute("aria-valuenow", "44");
    expect(bar).toHaveAttribute("aria-valuetext", "312 MB of 714 MB");
    expect(card.getByText("312 MB of 714 MB")).toBeVisible();
    expect(keys(card)).toEqual(["Cancel downloading Parakeet v2"]);
    await user.click(card.getByRole("button", { name: "Cancel downloading Parakeet v2" }));
    expect(onCancel).toHaveBeenCalledOnce();
  });

  it("says why a download failed, and Retry downloads again", async () => {
    const onDownload = vi.fn();
    const { user, card } = show({
      ...PARAKEET,
      state: { kind: "failed", said: "The download stopped halfway. Your connection dropped." },
      onDownload,
    });
    expect(card.getByText("The download stopped halfway. Your connection dropped.")).toBeVisible();
    await user.click(card.getByRole("button", { name: "Retry downloading Parakeet v2" }));
    expect(onDownload).toHaveBeenCalledOnce();
  });

  it("says why a model can't run here, with no key to press", () => {
    const { card } = show({
      ...PARAKEET,
      state: { kind: "unsupported", said: "Needs a Mac with Apple silicon." },
    });
    expect(card.getByText("Needs a Mac with Apple silicon.")).toBeVisible();
    expect(keys(card)).toEqual([]);
  });

  it("says a cloud service takes the user's key and is sent to the provider, and Set up asks for it", async () => {
    const onSetup = vi.fn();
    const { user, card } = show({ ...OPENAI, onSetup });
    expect(card.getByText("Your key")).toBeVisible();
    expect(card.getByText(/Sent to OpenAI/)).toBeVisible();
    expect(card.getByText(/gpt-4o-transcribe/)).toBeVisible();
    expect(keys(card)).toEqual(["Set up OpenAI"]);
    await user.click(card.getByRole("button", { name: "Set up OpenAI" }));
    expect(onSetup).toHaveBeenCalledOnce();
  });

  it("offers Use, Test and Remove key on a keyed cloud service", async () => {
    const onUse = vi.fn();
    const onRemove = vi.fn();
    const { user, card } = show({
      ...OPENAI,
      state: { kind: "ready" },
      onUse,
      onRemove,
      onTest: () => Promise.resolve({ works: true, said: "OpenAI took your key." }),
    });
    expect(keys(card)).toEqual(["Use OpenAI", "Test OpenAI key", "Remove OpenAI key"]);
    await user.click(card.getByRole("button", { name: "Use OpenAI" }));
    expect(onUse).toHaveBeenCalledOnce();
    await user.click(card.getByRole("button", { name: "Remove OpenAI key" }));
    expect(onRemove).toHaveBeenCalledOnce();
  });

  it("shows what Test found under the card", async () => {
    const { user, card } = show({
      ...OPENAI,
      state: { kind: "ready" },
      onTest: () => Promise.resolve({ works: false, said: "OpenAI refused the key." }),
    });
    await user.click(card.getByRole("button", { name: "Test OpenAI key" }));
    expect(await card.findByText("OpenAI refused the key.")).toBeVisible();
  });

  it("says a key set outside Settings comes from the environment, and offers no Remove key", () => {
    const { card } = show({
      ...OPENAI,
      state: { kind: "ready", keyFrom: "environment" },
      onUse: vi.fn(),
      onRemove: vi.fn(),
      onTest: () => Promise.resolve({ works: true, said: "" }),
    });
    expect(card.getByText(/Key set outside Settings/)).toBeVisible();
    expect(keys(card)).toEqual(["Use OpenAI", "Test OpenAI key"]);
  });

  it("offers Use and Delete on an installed local model", async () => {
    const onRemove = vi.fn();
    const { user, card } = show({
      ...PARAKEET,
      state: { kind: "ready" },
      onUse: vi.fn(),
      onRemove,
    });
    expect(keys(card)).toEqual(["Use Parakeet v2", "Delete Parakeet v2"]);
    await user.click(card.getByRole("button", { name: "Delete Parakeet v2" }));
    expect(onRemove).toHaveBeenCalledOnce();
  });

  it("marks the chosen one In use, with nothing to remove", () => {
    const local = show({
      ...PARAKEET,
      state: { kind: "chosen" },
      onUse: vi.fn(),
      onRemove: vi.fn(),
    });
    expect(local.card.getByText("In use")).toBeVisible();
    expect(keys(local.card)).toEqual([]);
  });

  it("keeps Test on the chosen cloud service", () => {
    const { card } = show({
      ...OPENAI,
      state: { kind: "chosen" },
      onRemove: vi.fn(),
      onTest: () => Promise.resolve({ works: true, said: "" }),
    });
    expect(card.getByText("In use")).toBeVisible();
    expect(keys(card)).toEqual(["Test OpenAI key"]);
  });

  it("disables its keys while a call runs", () => {
    const { card } = show({ ...PARAKEET, busy: true, onDownload: vi.fn() });
    expect(card.getByRole("button", { name: "Download Parakeet v2" })).toBeDisabled();
  });

  it("says a plan the user pays for is theirs, and offers Use and Test", async () => {
    const onUse = vi.fn();
    const { user, card } = show({
      name: "Claude",
      detail: "Pro or Max, through Claude Code",
      cost: "your-plan",
      where: { kind: "sent", to: "Anthropic" },
      state: { kind: "ready" },
      onUse,
      onTest: () => Promise.resolve({ works: true, said: "Claude Code is signed in." }),
    });
    expect(card.getByText("Your plan")).toBeVisible();
    expect(keys(card)).toEqual(["Use Claude", "Test Claude key"]);
    await user.click(card.getByRole("button", { name: "Use Claude" }));
    expect(onUse).toHaveBeenCalledOnce();
  });

  it("says a problem to act on under the card, a command in it set as code", () => {
    const { card } = show({
      ...OPENAI,
      problem: "Claude Code isn't signed in. Run `claude` once.",
    });
    const alert = card.getByRole("alert");
    expect(alert).toHaveTextContent("Claude Code isn't signed in. Run claude once.");
    expect(within(alert).getByText("claude", { selector: "code" })).toBeVisible();
  });

  it("offers Change beside Use and on the chosen one, when the page can change it", async () => {
    const onChange = vi.fn();
    const ready = show({ ...OPENAI, state: { kind: "ready" }, onUse: vi.fn(), onChange });
    expect(keys(ready.card)).toEqual(["Use OpenAI", "Change OpenAI"]);
    await ready.user.click(ready.card.getByRole("button", { name: "Change OpenAI" }));
    expect(onChange).toHaveBeenCalledOnce();
  });

  it("offers Change on the chosen one, beside Test", () => {
    const { card } = show({
      ...OPENAI,
      state: { kind: "chosen" },
      onChange: vi.fn(),
      onTest: () => Promise.resolve({ works: true, said: "" }),
    });
    expect(keys(card)).toEqual(["Test OpenAI key", "Change OpenAI"]);
  });
});
