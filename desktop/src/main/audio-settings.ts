// Local microphone Settings, validated and persisted before acknowledging a change.
import { answer } from "./answer";
import { audioEdge } from "../preload/edges/audio";
import { audioPreferences, type AudioInput, type AudioInputs } from "../shared/audio-preferences";
import { isRecord } from "../shared/narrow";
import {
  readAudioPreferences,
  readSounds,
  writeAudioPreferences,
  writeSounds,
} from "./desktop-state";
import type { Helper } from "./helper";

export function startAudioSettings(helper: Helper, sounds: (on: boolean) => void): void {
  answer(audioEdge, {
    read: () => readAudioPreferences(),
    // The Sounds switch (P14): kept with this computer's own settings, told to the capsule.
    sounds: () => readSounds(),
    setSounds: (_event, on: unknown) => {
      const next = on === true;
      try {
        writeSounds(next);
      } catch {
        // The switch as it was: a read now can fail as the save did (another program holding the
        // file) and answer the default.
        return !next;
      }
      sounds(next);
      return next;
    },
    inputs: async (): Promise<AudioInputs> => {
      const reply = await helper.audioInputs();
      if (!reply.ok || !Array.isArray(reply.devices)) return { kind: "unavailable" };
      const devices: AudioInput[] = [];
      for (const raw of reply.devices) {
        if (
          !isRecord(raw) ||
          typeof raw.id !== "string" ||
          typeof raw.name !== "string" ||
          typeof raw.isDefault !== "boolean"
        )
          return { kind: "unavailable" };
        devices.push({ id: raw.id, name: raw.name, isDefault: raw.isDefault });
      }
      return { kind: "ready", devices };
    },
    choose: (_event, raw: unknown) => {
      const preferences = audioPreferences(raw);
      if (!preferences) return "Choose a valid microphone order.";
      try {
        writeAudioPreferences({ preferences });
        return null;
      } catch {
        return "Couldn't save microphone choices. Your previous choices are kept.";
      }
    },
  });
}
