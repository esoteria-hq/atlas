// Settings names the primary choice without changing the recorder's ordered fallback policy.
import type { AudioInputs, MicrophoneChoice } from "../../../shared/audio-preferences";

export const choiceValue = (choice: MicrophoneChoice): string =>
  choice.kind === "system" ? "system" : `device:${choice.name}`;
export const choiceName = (choice: MicrophoneChoice): string =>
  choice.kind === "system" ? "Automatic" : choice.name;
export const primaryChoice = (order: readonly MicrophoneChoice[]): MicrophoneChoice =>
  order[0] ?? { kind: "system" };
export const choiceFromValue = (value: string): MicrophoneChoice =>
  value === "system" ? { kind: "system" } : { kind: "device", name: value.slice(7) };

export function withPrimary({
  order,
  value,
}: {
  order: readonly MicrophoneChoice[];
  value: string;
}) {
  return [choiceFromValue(value), ...order.filter((choice) => choiceValue(choice) !== value)];
}
export function availableChoices({
  inputs,
  saved,
}: {
  inputs: AudioInputs;
  saved: readonly MicrophoneChoice[];
}): MicrophoneChoice[] {
  const names = new Set([
    ...(inputs.kind === "ready" ? inputs.devices.map((device) => device.name) : []),
    ...saved.flatMap((choice) => (choice.kind === "device" ? [choice.name] : [])),
  ]);
  return [
    { kind: "system" },
    ...[...names].map((name): MicrophoneChoice => ({ kind: "device", name })),
  ];
}
