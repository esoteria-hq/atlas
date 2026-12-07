// Ordered microphone choices survive persistence and preserve unrelated desktop settings.
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, it } from "vitest";
import {
  readAudioPreferences,
  writeAudioPreferences,
  readKeyChoices,
  writeKeyChoices,
} from "../../src/main/desktop-state";
import { DEFAULT_KEYS } from "../../src/shared/keys";

it("keeps a meeting override distinct from inheritance and preserves keyboard preferences", async () => {
  const path = join(mkdtempSync(join(tmpdir(), "atlas-audio-prefs-")), "desktop-state.json");
  writeKeyChoices({ ...DEFAULT_KEYS, composeMode: "tap" }, path);
  const prefs = {
    microphones: [{ kind: "device", name: "USB microphone" }, { kind: "system" }],
    meetings: [],
  } as const;
  writeAudioPreferences({ preferences: prefs, path });
  expect(await readAudioPreferences(path)).toEqual(prefs);
  expect(readKeyChoices(path)?.composeMode).toBe("tap");
  writeAudioPreferences({ preferences: { ...prefs, meetings: null }, path });
  expect((await readAudioPreferences(path)).meetings).toBeNull();
});
