// Settings' Your keys on a Mac.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { defaultKeys } from "../../src/shared/keys";
import { HEALTHY, type KeysHealth } from "../../src/shared/key-health";
import { FakeKeys } from "./fake-keys";
import { openMainWindow, settingsTo, statuses } from "./open-main-window";

async function openKeys(keys = new FakeKeys(), platform = "darwin") {
  const page = await openMainWindow({ keys, platform });
  await settingsTo(page.user, "Voice and keys");
  await screen.findByRole("heading", { level: 1, name: "Settings" });
  return { ...page, keys };
}

const card = (name: "Dictate" | "Talk to Atlas") => screen.getByRole("region", { name });
const press = (code: string, mods: { alt?: boolean; shift?: boolean; meta?: boolean } = {}) => {
  fireEvent.keyDown(window, {
    code,
    key: code,
    altKey: !!mods.alt,
    shiftKey: !!mods.shift,
    metaKey: !!mods.meta,
  });
  fireEvent.keyUp(window, { code, key: code });
};

describe("choosing the keys on a Mac", () => {
  it("Change listens for the new chord, which becomes the key, and fn is a press away", async () => {
    const { user, keys } = await openKeys();
    await user.click(within(card("Dictate")).getByRole("button", { name: "Change" }));
    expect(within(card("Dictate")).getByText("Press the new Dictate keys")).toBeInTheDocument();
    expect(keys.captures).toEqual([true]);
    press("KeyD", { alt: true, shift: true });
    await waitFor(() => expect(statuses()).toContain("Dictate is now ⌥⇧D."));
    expect(keys.chosen.at(-1)?.dictate).toEqual({
      code: "KeyD",
      keycode: 2,
      modifiers: ["option", "shift"],
    });
    await waitFor(() => expect(keys.captures).toEqual([true, false]));
    expect(await within(card("Dictate")).findByText("⌥⇧D")).toBeInTheDocument();

    await user.click(within(card("Dictate")).getByRole("button", { name: "Use fn" }));
    await waitFor(() => expect(keys.chosen.at(-1)?.dictate).toBe("fn"));
    expect(await within(card("Dictate")).findByText("fn")).toBeInTheDocument();
  });

  it("a chord macOS keeps, or the other key's, is refused and the picker listens on", async () => {
    const { user, keys } = await openKeys();
    await user.click(within(card("Dictate")).getByRole("button", { name: "Change" }));
    press("Space", { meta: true });
    expect(
      await within(card("Dictate")).findByText("macOS keeps that combo for itself. Try another."),
    ).toBeInTheDocument();
    press("Space", { alt: true });
    expect(
      await within(card("Dictate")).findByText(
        "That is the Talk to Atlas key (⌥Space). Try another.",
      ),
    ).toBeInTheDocument();
    press("Tab", { alt: true });
    expect(
      await within(card("Dictate")).findByText(
        "Tab moves between windows and fields. Try another.",
      ),
    ).toBeInTheDocument();
    expect(keys.chosen).toEqual([]);
    press("Escape");
    await waitFor(() => expect(keys.captures).toEqual([true, false]));
    expect(within(card("Dictate")).getByText("fn")).toBeInTheDocument();
  });

  it("a chord another app holds keeps the current key, saying so", async () => {
    const keys = new FakeKeys();
    keys.refusal = "Another app holds ⌥⌘K. Kept the current keys.";
    const { user } = await openKeys(keys);
    await user.click(within(card("Talk to Atlas")).getByRole("button", { name: "Change" }));
    press("KeyK", { alt: true, meta: true });
    expect(
      await within(card("Talk to Atlas")).findByText(
        "Another app holds ⌥⌘K. Kept the current keys.",
      ),
    ).toBeInTheDocument();
    expect(
      within(card("Talk to Atlas")).getByText("Press the new Talk to Atlas keys"),
    ).toBeInTheDocument();
  });

  it("each key is held or tapped", async () => {
    const { user, keys } = await openKeys();
    await user.click(
      within(within(card("Dictate")).getByRole("radiogroup")).getByRole("radio", { name: "Tap" }),
    );
    await waitFor(() => expect(keys.chosen.at(-1)?.dictateMode).toBe("tap"));
    expect(
      within(card("Dictate")).getByText(/^Tap anywhere to start, and tap again to stop\./),
    ).toBeInTheDocument();
  });

  it("can change both keys and their press modes on Windows", async () => {
    const keys = new FakeKeys();
    keys.choices = defaultKeys("win32");
    const { user } = await openKeys(keys, "win32");
    expect(within(card("Dictate")).getByText("Right Ctrl")).toBeInTheDocument();
    expect(within(card("Talk to Atlas")).getByText("Alt+Shift+Space")).toBeInTheDocument();
    await user.click(within(card("Dictate")).getByRole("button", { name: "Change" }));
    press("KeyD", { alt: true, shift: true });
    await waitFor(() => expect(statuses()).toContain("Dictate is now Alt+Shift+D."));
    expect(keys.chosen.at(-1)?.dictate).toEqual({
      code: "KeyD",
      keycode: 2,
      modifiers: ["option", "shift"],
    });
  });
});

// Linux has no helper, so Dictate is Alt+Shift+Space and every key a tap
// (docs/adr/2026-12-03-atlas-ships-a-linux-appimage.md).
describe("the keys on Linux", () => {
  const onLinux = async () => {
    const keys = new FakeKeys();
    keys.choices = defaultKeys("linux");
    keys.health = {
      ...HEALTHY,
      trouble: "helper_missing",
      backup: { code: "Space", keycode: 49, modifiers: ["option", "shift"] },
    };
    return openKeys(keys, "linux");
  };

  it("Dictate is Alt+Shift+Space, tapped, with no key it can't hear and no Hold", async () => {
    await onLinux();
    expect(screen.getByText("Tap one anywhere on this computer")).toBeInTheDocument();
    const dictate = card("Dictate");
    expect(within(dictate).getByText("Alt+Shift+Space")).toBeInTheDocument();
    expect(dictate).toHaveTextContent(
      "Types what you say into any app. Tap anywhere to start, and tap again to stop.",
    );
    expect(dictate).not.toHaveTextContent(/Right Ctrl|can't be heard/);
    expect(within(dictate).queryByRole("radiogroup")).toBeNull();
    expect(screen.queryByRole("region", { name: /can't hear|couldn't start/ })).toBeNull();
  });

  it("the picker offers no mouse button, which Linux can't hear", async () => {
    const { user } = await onLinux();
    await user.click(within(card("Dictate")).getByRole("button", { name: "Change" }));
    expect(card("Dictate")).toHaveTextContent("Esc keeps the current key.");
    expect(card("Dictate")).not.toHaveTextContent("mouse button");
  });

  it("Talk to Atlas is Alt+Space, tapped, with no Hold", async () => {
    await onLinux();
    const compose = card("Talk to Atlas");
    expect(within(compose).getByText("Alt+Space")).toBeInTheDocument();
    expect(compose).toHaveTextContent(
      "Ask or tell Atlas anything. Tap anywhere to start, and tap again to stop.",
    );
    expect(within(compose).queryByRole("radiogroup")).toBeNull();
  });

  it("a chord the user chose for Dictate goes back to Alt+Shift+Space", async () => {
    const { user, keys } = await onLinux();
    await user.click(within(card("Dictate")).getByRole("button", { name: "Change" }));
    press("KeyD", { alt: true, shift: true });
    await waitFor(() => expect(statuses()).toContain("Dictate is now Alt+Shift+D."));
    await user.click(within(card("Dictate")).getByRole("button", { name: "Use Alt+Shift+Space" }));
    await waitFor(() => expect(keys.chosen.at(-1)?.dictate).toBe("fn"));
    expect(statuses()).toContain("Dictate is now Alt+Shift+Space.");
  });

  it("another app holding Alt+Shift+Space: Dictate names Ctrl+Shift+Space, the key it is on, and says why", async () => {
    const keys = new FakeKeys();
    keys.choices = defaultKeys("linux");
    keys.health = {
      ...HEALTHY,
      trouble: "helper_missing",
      backup: { code: "Space", keycode: 49, modifiers: ["control", "shift"] },
    };
    await openKeys(keys, "linux");
    const dictate = card("Dictate");
    expect(within(dictate).getByText("Ctrl+Shift+Space")).toBeInTheDocument();
    expect(within(dictate).queryByText("Alt+Shift+Space")).toBeNull();
    expect(dictate).toHaveTextContent(
      "Another app uses Alt+Shift+Space, so Dictate is on Ctrl+Shift+Space.",
    );
  });

  it("another app holding every key Dictate can take: says so, and Choose another key opens its picker", async () => {
    const keys = new FakeKeys();
    keys.choices = defaultKeys("linux");
    keys.health = { ...HEALTHY, trouble: "helper_missing", backup: null, taken: ["dictate"] };
    const { user } = await openKeys(keys, "linux");
    const here = await screen.findByRole("region", { name: "Another app uses Alt+Shift+Space." });
    await user.click(within(here).getByRole("button", { name: "Choose another key" }));
    expect(within(card("Dictate")).getByRole("button", { name: "Cancel" })).toBeInTheDocument();
  });

  it("another app holding Alt+Space: says so, and Choose another key opens Talk to Atlas's picker", async () => {
    const keys = new FakeKeys();
    keys.choices = defaultKeys("linux");
    keys.health = {
      ...HEALTHY,
      trouble: "helper_missing",
      backup: { code: "Space", keycode: 49, modifiers: ["option", "shift"] },
      taken: ["compose"],
    };
    const { user } = await openKeys(keys, "linux");
    const here = await screen.findByRole("region", { name: "Another app uses Alt+Space." });
    await user.click(within(here).getByRole("button", { name: "Choose another key" }));
    expect(
      within(card("Talk to Atlas")).getByRole("button", { name: "Cancel" }),
    ).toBeInTheDocument();
  });

  it("Talk to Atlas can't take Dictate's Alt+Shift+Space", async () => {
    const { user, keys } = await onLinux();
    await user.click(within(card("Talk to Atlas")).getByRole("button", { name: "Change" }));
    press("Space", { alt: true, shift: true });
    expect(
      await within(card("Talk to Atlas")).findByText(
        "That is the Dictate key (Alt+Shift+Space). Try another.",
      ),
    ).toBeInTheDocument();
    expect(keys.chosen).toEqual([]);
  });
});

const OPTION_SHIFT_SPACE = { code: "Space", keycode: 49, modifiers: ["option", "shift"] } as const;
const unheard = (health: Partial<KeysHealth>): FakeKeys => {
  const keys = new FakeKeys();
  keys.health = { ...HEALTHY, ...health };
  return keys;
};

describe("a key that doesn't work says so, and how to fix it", () => {
  it("all well, no notice", async () => {
    await openKeys();
    expect(
      screen.queryByRole("region", {
        name: /can't listen|permission|can't hear|couldn't start|globe key/,
      }),
    ).toBeNull();
  });

  it("Accessibility off: the reason, its settings page, and the backup key Dictate is on meanwhile", async () => {
    const keys = unheard({
      trouble: "accessibility_denied",
      backup: { ...OPTION_SHIFT_SPACE, modifiers: ["option", "shift"] },
    });
    const { user, computer } = await openKeys(keys);
    const here = await screen.findByRole("region", { name: "fn can't listen yet." });
    expect(here).toHaveTextContent(
      "macOS hasn't let Atlas watch the keys or type for you. Turn on Accessibility for Atlas, then come back. Meanwhile Dictate is on ⌥⇧Space: tap it to start and tap it again to stop. ⌥Space still works as a tap: tap to start, tap again to stop.",
    );
    await user.click(within(here).getByRole("button", { name: "Open Accessibility settings" }));
    expect(computer.opened).toEqual(["accessibility"]);
    expect(
      within(card("Dictate")).getByText(
        /fn can't be heard right now, so Dictate is on ⌥⇧Space for now/,
      ),
    ).toBeInTheDocument();
  });

  it("Input Monitoring off has its own words and button", async () => {
    const { user, computer } = await openKeys(unheard({ trouble: "input_monitoring_denied" }));
    const here = await screen.findByRole("region", {
      name: "Atlas needs one more keyboard permission.",
    });
    expect(here).toHaveTextContent("Turn on Input Monitoring for Atlas, then come back.");
    await user.click(within(here).getByRole("button", { name: "Open Input Monitoring settings" }));
    expect(computer.opened).toEqual(["input_monitoring"]);
  });

  it("a helper that didn't start can be tried again, and the notice goes once the keys work", async () => {
    const keys = unheard({ trouble: "helper_failed" });
    keys.afterRetry = HEALTHY;
    const { user } = await openKeys(keys);
    const here = await screen.findByRole("region", {
      name: "Atlas couldn't start listening for fn.",
    });
    expect(here).toHaveTextContent("Its key helper is on this Mac but didn't start.");
    await user.click(within(here).getByRole("button", { name: "Try again" }));
    expect(keys.retries).toBe(1);
    await waitFor(() =>
      expect(
        screen.queryByRole("region", { name: "Atlas couldn't start listening for fn." }),
      ).toBeNull(),
    );
  });

  it("a helper missing from this Mac never blames the keyboard", async () => {
    await openKeys(unheard({ trouble: "helper_missing" }));
    expect(
      await screen.findByRole("region", { name: "Atlas can't hear fn on this Mac." }),
    ).toHaveTextContent(
      "Nothing is wrong with your keyboard; reinstalling Atlas puts the helper back.",
    );
  });

  it("a key another app holds is named, and Choose another key opens its picker listening", async () => {
    const { user } = await openKeys(unheard({ taken: ["compose"] }));
    const here = await screen.findByRole("region", { name: "Another app uses ⌥Space." });
    expect(here).toHaveTextContent(/^Another app uses ⌥Space\.Choose another key$/);

    await user.click(within(here).getByRole("button", { name: "Choose another key" }));

    expect(
      within(card("Talk to Atlas")).getByRole("button", { name: "Cancel" }),
    ).toBeInTheDocument();
  });

  it("an app that also opens on ⌥Space is named, with a key to choose another (live-test-fixes 24)", async () => {
    const { user } = await openKeys(unheard({ composeAlso: "ChatGPT" }));
    const here = await screen.findByRole("region", { name: "ChatGPT also opens on ⌥Space." });
    expect(here).toHaveTextContent(/^ChatGPT also opens on ⌥Space\.Choose another key$/);
    await user.click(within(here).getByRole("button", { name: "Choose another key" }));
    expect(
      within(card("Talk to Atlas")).getByRole("button", { name: "Cancel" }),
    ).toBeInTheDocument();
  });

  it("the globe key's other job is set to Do Nothing in one press", async () => {
    const keys = unheard({ globeKeyAlso: "opens the emoji picker" });
    const { user } = await openKeys(keys);
    const here = await screen.findByRole("region", { name: "Your Mac also uses the globe key." });
    expect(here).toHaveTextContent(
      'macOS opens the emoji picker each time you let go of it, on top of Atlas listening. Set "Press 🌐 key to" to Do Nothing and the key is Atlas\'s alone.',
    );
    await user.click(within(here).getByRole("button", { name: "Set the globe key to Do Nothing" }));
    expect(keys.globeFixes).toBe(1);
    await waitFor(() =>
      expect(
        screen.queryByRole("region", { name: "Your Mac also uses the globe key." }),
      ).toBeNull(),
    );
  });

  it("news from main shows at once", async () => {
    const keys = new FakeKeys();
    await openKeys(keys);
    keys.tell({ ...HEALTHY, trouble: "input_monitoring_denied" });
    expect(
      await screen.findByRole("region", { name: "Atlas needs one more keyboard permission." }),
    ).toBeInTheDocument();
  });
});

describe("open at login", () => {
  const loginItem = (on: boolean | null) => {
    const item = { on, sets: [] as boolean[] };
    return {
      item,
      bridge: {
        openAtLogin: {
          read: async () => item.on,
          set: async (to: boolean) => {
            item.sets.push(to);
            item.on = to;
            return to;
          },
        },
      },
    };
  };

  it("is a switch beside the keys, which turns it off and on", async () => {
    const { item, bridge } = loginItem(true);
    const page = await openMainWindow({ bridge });
    await settingsTo(page.user, "Voice and keys");
    const toggle = await screen.findByRole("switch", { name: "Open Atlas at login" });
    expect(toggle).toHaveAttribute("aria-checked", "true");
    await page.user.click(toggle);
    await waitFor(() => expect(toggle).toHaveAttribute("aria-checked", "false"));
    expect(item.sets).toEqual([false]);
    await page.user.click(toggle);
    await waitFor(() => expect(toggle).toHaveAttribute("aria-checked", "true"));
    expect(item.sets).toEqual([false, true]);
  });

  it("isn't offered where this Atlas can't open at login", async () => {
    const page = await openMainWindow({ bridge: loginItem(null).bridge });
    await settingsTo(page.user, "Voice and keys");
    await screen.findByRole("heading", { level: 1, name: "Settings" });
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.queryByRole("switch", { name: "Open Atlas at login" })).toBeNull();
  });
});

describe("show the capsule in recordings", () => {
  const kept = () => {
    const switched = { on: false, sets: [] as boolean[] };
    return {
      switched,
      bridge: {
        capsuleRecordings: {
          read: async () => switched.on,
          set: async (to: boolean) => {
            switched.sets.push(to);
            switched.on = to;
            return to;
          },
        },
      },
    };
  };
  const NAME = "Show the capsule in recordings";

  it("is an off switch beside the keys, which says screen shares show the words heard too", async () => {
    const { switched, bridge } = kept();
    const page = await openMainWindow({ bridge });
    await settingsTo(page.user, "Voice and keys");
    const toggle = await screen.findByRole("switch", { name: NAME });
    expect(toggle).toHaveAttribute("aria-checked", "false");
    const row = toggle.closest("li");
    expect(row?.textContent).toMatch(/screen shares/);
    expect(row?.textContent).toMatch(/words it heard/);

    await page.user.click(toggle);
    await waitFor(() => expect(toggle).toHaveAttribute("aria-checked", "true"));
    await page.user.click(toggle);
    await waitFor(() => expect(toggle).toHaveAttribute("aria-checked", "false"));
    expect(switched.sets).toEqual([true, false]);
  });

  it("isn't offered where there is no capsule", async () => {
    const page = await openMainWindow({});
    await settingsTo(page.user, "Voice and keys");
    await screen.findByRole("heading", { level: 1, name: "Settings" });
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.queryByRole("switch", { name: NAME })).toBeNull();
  });
});

it("binds a modifier-only Compose shortcut on release", async () => {
  const { user, keys } = await openKeys();
  await user.click(within(card("Talk to Atlas")).getByRole("button", { name: "Change" }));
  fireEvent.keyDown(window, { key: "Alt", code: "AltLeft", altKey: true });
  fireEvent.keyDown(window, { key: "Shift", code: "ShiftLeft", altKey: true, shiftKey: true });
  fireEvent.keyUp(window, { key: "Shift", code: "ShiftLeft", altKey: true });
  await waitFor(() =>
    expect(keys.chosen.at(-1)?.compose).toEqual({
      kind: "modifiers",
      modifiers: ["option", "shift"],
    }),
  );
});

it("on Linux names the modifiers held while picking as its keyboard prints them", async () => {
  const keys = new FakeKeys();
  keys.choices = defaultKeys("linux");
  const { user } = await openKeys(keys, "linux");
  await user.click(within(card("Talk to Atlas")).getByRole("button", { name: "Change" }));
  fireEvent.keyDown(window, { key: "Control", code: "ControlLeft", ctrlKey: true });
  fireEvent.keyDown(window, { key: "Alt", code: "AltLeft", ctrlKey: true, altKey: true });
  expect(await within(card("Talk to Atlas")).findByText("Ctrl+Alt")).toBeInTheDocument();
  expect(card("Talk to Atlas")).not.toHaveTextContent(/[⌃⌥⇧⌘]/);
});

it("captures sided modifiers as one gesture and ignores the remaining releases", async () => {
  const { user, keys } = await openKeys();
  await user.click(within(card("Talk to Atlas")).getByRole("button", { name: "Change" }));
  await user.click(screen.getByRole("checkbox", { name: "Distinguish left and right modifiers" }));
  fireEvent.keyDown(window, { key: "Alt", code: "AltRight", altKey: true });
  fireEvent.keyDown(window, { key: "d", code: "KeyD", altKey: true });
  fireEvent.keyUp(window, { key: "d", code: "KeyD", altKey: true });
  fireEvent.keyUp(window, { key: "Alt", code: "AltRight" });
  await waitFor(() => expect(keys.chosen).toHaveLength(1));
  expect(keys.chosen[0]?.compose).toEqual({
    code: "KeyD",
    keycode: 2,
    modifiers: ["option_right"],
  });
});

it("captures a middle mouse binding with its held modifiers", async () => {
  const { user, keys } = await openKeys();
  await user.click(within(card("Talk to Atlas")).getByRole("button", { name: "Change" }));
  fireEvent.keyDown(window, { key: "Alt", code: "AltLeft", altKey: true });
  fireEvent.pointerDown(window, { button: 1, altKey: true });
  await waitFor(() =>
    expect(keys.chosen.at(-1)?.compose).toEqual({
      kind: "mouse",
      button: 2,
      modifiers: ["option"],
    }),
  );
});

it("lets a self-hosted Windows user save and remove a Deepgram key for speech", async () => {
  const { FakeEngine } = await import("./fake-engine");
  const engine = new FakeEngine();
  engine.speech.view = {
    hosted: false,
    model: "parakeet-tdt-0.6b-v3",
    deepgram_key_set: false,
    local_supported: false,
    local_state: "unsupported",
  };
  const page = await openMainWindow({ engine, keys: new FakeKeys(), platform: "win32" });
  await settingsTo(page.user, "Voice and keys");
  const speech = await screen.findByRole("region", { name: "Speech recognition" });
  expect(
    within(speech).getByText("Add a Deepgram key to use speech on this computer"),
  ).toBeVisible();

  await page.user.type(within(speech).getByLabelText("Deepgram API key"), "dg-test-key");
  await page.user.click(within(speech).getByRole("button", { name: "Save key" }));
  await waitFor(() => expect(within(speech).getByText("Active: Deepgram Nova-3")).toBeVisible());
  expect(within(speech).getByRole("button", { name: "Remove key" })).toBeVisible();

  await page.user.click(within(speech).getByRole("button", { name: "Remove key" }));
  await waitFor(() =>
    expect(within(speech).queryByRole("button", { name: "Remove key" })).toBeNull(),
  );
});
