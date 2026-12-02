// This computer's microphone order, shared by short takes, meeting capture and Settings.
import { isRecord } from "./narrow";

export type MicrophoneChoice = { kind: "system" } | { kind: "device"; name: string };
export interface AudioPreferences {
  microphones: readonly MicrophoneChoice[];
  /** null inherits the global order; an empty override means system default. */
  meetings: readonly MicrophoneChoice[] | null;
}
export interface AudioInput {
  id: string;
  name: string;
  isDefault: boolean;
}
export type AudioInputs = { kind: "ready"; devices: AudioInput[] } | { kind: "unavailable" };
export const DEFAULT_AUDIO: AudioPreferences = {
  microphones: [{ kind: "system" }],
  meetings: null,
};

export function microphoneOrder(value: unknown): MicrophoneChoice[] | null {
  if (!Array.isArray(value) || value.length > 16) return null;
  const result: MicrophoneChoice[] = [];
  const seen = new Set<string>();
  for (const item of value) {
    if (!isRecord(item)) return null;
    if (item.kind === "system") {
      if (!seen.has("system")) result.push({ kind: "system" });
      seen.add("system");
    } else if (
      item.kind === "device" &&
      typeof item.name === "string" &&
      item.name.trim() &&
      item.name.length <= 500
    ) {
      const key = `device:${item.name}`;
      if (!seen.has(key)) result.push({ kind: "device", name: item.name });
      seen.add(key);
    } else return null;
  }
  return result;
}

export function audioPreferences(value: unknown): AudioPreferences | null {
  if (!isRecord(value)) return null;
  const microphones = microphoneOrder(value.microphones);
  const meetings = value.meetings === null ? null : microphoneOrder(value.meetings);
  return microphones && (value.meetings === null || meetings) ? { microphones, meetings } : null;
}

export function recordingMicrophones({
  preferences,
  meeting = false,
}: {
  preferences: AudioPreferences;
  meeting?: boolean;
}): readonly MicrophoneChoice[] {
  const order = meeting
    ? (preferences.meetings ?? preferences.microphones)
    : preferences.microphones;
  return order.length ? order : [{ kind: "system" }];
}

export const nativeMicrophones = (order: readonly MicrophoneChoice[]): (string | null)[] =>
  order.map((choice) => (choice.kind === "system" ? null : choice.name));
