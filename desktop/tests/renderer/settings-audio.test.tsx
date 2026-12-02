// Settings keeps draft microphone choices separate from persisted recording preferences.
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { MicrophoneSettings } from "../../src/renderer/app/settings/MicrophoneSettings";
import type { AudioInputs, AudioPreferences } from "../../src/shared/audio-preferences";

function setup({
  preferences: initial = { microphones: [{ kind: "system" }], meetings: null },
  inputs = async (): Promise<AudioInputs> => ({
    kind: "ready",
    devices: [
      { id: "laptop", name: "MacBook Air Microphone", isDefault: true },
      { id: "usb", name: "USB mic", isDefault: false },
    ],
  }),
  problem = null,
}: {
  preferences?: AudioPreferences;
  inputs?: () => Promise<AudioInputs>;
  problem?: string | null;
} = {}) {
  let preferences = initial;
  const choose = vi.fn(async (next: AudioPreferences) => {
    if (!problem) preferences = next;
    return problem;
  });
  const scan = vi.fn(inputs);
  vi.stubGlobal(
    "window",
    Object.assign(window, {
      atlas: {
        audio: {
          read: async () => preferences,
          inputs: scan,
          choose,
        },
      },
    }),
  );
  const user = userEvent.setup();
  render(<MicrophoneSettings />);
  return { user, choose, scan, read: () => preferences };
}
async function openPicker(user: ReturnType<typeof userEvent.setup>) {
  const row = await screen.findByRole("region", { name: "Microphone" });
  await user.click(await within(row).findByRole("button", { name: "Change" }));
  return screen.findByRole("dialog", { name: "Choose a microphone" });
}

it("shows one microphone row and keeps the advanced controls collapsed", async () => {
  const { choose } = setup();
  const row = await screen.findByRole("region", { name: "Microphone" });
  expect(await within(row).findByText("Automatic")).toBeInTheDocument();
  expect(within(row).getByRole("button", { name: "Change" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Refresh microphones" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Up" })).toBeNull();
  expect(screen.queryByRole("combobox", { name: "Meeting microphone" })).toBeNull();
  expect(screen.getByRole("button", { name: "Advanced audio" })).toHaveAttribute(
    "aria-expanded",
    "false",
  );
  expect(choose).not.toHaveBeenCalled();
});

it("refreshes when opened and discards Cancel and Escape drafts", async () => {
  const { user, choose, scan } = setup();
  const dialog = await openPicker(user);
  await user.click(within(dialog).getByRole("radio", { name: "USB mic" }));
  await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(choose).not.toHaveBeenCalled();
  const again = await openPicker(user);
  expect(within(again).getByRole("radio", { name: "Automatic" })).toBeChecked();
  await user.click(within(again).getByRole("radio", { name: "USB mic" }));
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(choose).not.toHaveBeenCalled();
  expect(scan).toHaveBeenCalledTimes(3);
});

it("Done changes the primary while preserving backup order and meeting overrides", async () => {
  const preferences: AudioPreferences = {
    microphones: [
      { kind: "device", name: "Old USB mic" },
      { kind: "system" },
      { kind: "device", name: "USB mic" },
    ],
    meetings: [{ kind: "device", name: "Meeting mic" }],
  };
  const { user, read } = setup({ preferences });
  const dialog = await openPicker(user);
  expect(within(dialog).getByRole("radio", { name: "Old USB mic (not connected)" })).toBeChecked();
  await user.click(within(dialog).getByRole("radio", { name: "USB mic" }));
  await user.click(within(dialog).getByRole("button", { name: "Done" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(read()).toEqual({
    microphones: [
      { kind: "device", name: "USB mic" },
      { kind: "device", name: "Old USB mic" },
      { kind: "system" },
    ],
    meetings: preferences.meetings,
  });
  expect(
    within(screen.getByRole("region", { name: "Microphone" })).getByText("USB mic"),
  ).toBeInTheDocument();
});

it("keeps saved names on unknown scans and leaves a failed save open for recovery", async () => {
  const preferences: AudioPreferences = {
    microphones: [{ kind: "device", name: "USB" }],
    meetings: null,
  };
  const { user, read } = setup({
    preferences,
    inputs: async () => {
      throw new Error("scan failed");
    },
    problem: "Couldn't save microphone choices. Your previous choices are kept.",
  });
  const dialog = await openPicker(user);
  expect(within(dialog).getByRole("radio", { name: "USB" })).toBeChecked();
  expect(screen.queryByText(/not connected/)).toBeNull();
  expect(within(dialog).getByText(/Can't list microphones/)).toBeInTheDocument();
  await user.click(within(dialog).getByRole("radio", { name: "Automatic" }));
  await user.click(within(dialog).getByRole("button", { name: "Done" }));
  expect(await within(dialog).findByText(/Couldn't save microphone choices/)).toBeInTheDocument();
  expect(screen.getByRole("dialog")).toBeInTheDocument();
  expect(read()).toEqual(preferences);
  expect(
    within(screen.getByRole("region", { name: "Microphone", hidden: true })).getByText("USB"),
  ).toBeInTheDocument();
  await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("opens Advanced without writes and saves meeting override and system fallback", async () => {
  const { user, choose, read } = setup({
    preferences: {
      microphones: [
        { kind: "device", name: "USB mic" },
        { kind: "device", name: "Offline backup" },
      ],
      meetings: null,
    },
  });
  await screen.findByText("USB mic");
  await user.click(screen.getByRole("button", { name: "Advanced audio" }));
  expect(choose).not.toHaveBeenCalled();
  await user.selectOptions(screen.getByRole("combobox", { name: "Meeting microphone" }), "system");
  await waitFor(() => expect(read().meetings).toEqual([{ kind: "system" }]));
  await user.click(screen.getByRole("checkbox", { name: /Use the system microphone/ }));
  await waitFor(() =>
    expect(read().microphones).toEqual([
      { kind: "device", name: "USB mic" },
      { kind: "device", name: "Offline backup" },
      { kind: "system" },
    ]),
  );
  expect(read().meetings).toEqual([{ kind: "system" }]);
  await user.selectOptions(screen.getByRole("combobox", { name: "Meeting microphone" }), "inherit");
  await waitFor(() => expect(read().meetings).toBeNull());
});

it("keeps the full backup editor behind Advanced with explicit save", async () => {
  const { user, read, choose } = setup({
    preferences: {
      microphones: [{ kind: "device", name: "Old USB mic" }, { kind: "system" }],
      meetings: null,
    },
  });
  await screen.findByText("Old USB mic");
  await user.click(screen.getByRole("button", { name: "Advanced audio" }));
  await user.click(screen.getByRole("button", { name: "Manage backup order" }));
  const dialog = await screen.findByRole("dialog", { name: "Microphone backup order" });
  await user.click(
    within(dialog).getByRole("checkbox", { name: "Use the same microphones for meetings" }),
  );
  await user.selectOptions(
    within(dialog).getByRole("combobox", { name: "Add meeting microphone" }),
    "device:USB mic",
  );
  await user.click(within(dialog).getByRole("button", { name: "Move meeting USB mic up" }));
  expect(choose).not.toHaveBeenCalled();
  await user.click(within(dialog).getByRole("button", { name: "Done" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(read().microphones).toEqual([{ kind: "device", name: "Old USB mic" }, { kind: "system" }]);
  expect(read().meetings).toEqual([
    { kind: "device", name: "Old USB mic" },
    { kind: "device", name: "USB mic" },
    { kind: "system" },
  ]);
});
