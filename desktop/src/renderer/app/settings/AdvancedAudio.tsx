// Less common microphone choices stay out of the main Voice and keys page.
import type { AudioInputs, AudioPreferences } from "../../../shared/audio-preferences";
import { Button } from "../../components/ui/button";
import { Select } from "../../components/ui/select";
import {
  availableChoices,
  choiceName,
  choiceValue,
  primaryChoice,
  withPrimary,
} from "./microphone-choices";

export function AdvancedAudio({
  preferences,
  inputs,
  saving,
  onSave,
  onBackups,
}: {
  preferences: AudioPreferences;
  inputs: AudioInputs;
  saving: boolean;
  onSave(next: AudioPreferences): void;
  onBackups(): void;
}) {
  const choices = availableChoices({ inputs, saved: preferences.meetings ?? [] });
  const automatic = primaryChoice(preferences.microphones).kind === "system";
  return (
    <fieldset
      id="advanced-audio"
      disabled={saving}
      className="flex flex-col items-start gap-4 rounded-paper-2 border-0 bg-paper-2 p-sheet shadow-(--shadow-card)"
    >
      <label className="flex w-full flex-col gap-2 text-meta">
        Meeting microphone
        <Select
          className="w-full"
          aria-label="Meeting microphone"
          value={
            preferences.meetings === null
              ? "inherit"
              : choiceValue(primaryChoice(preferences.meetings))
          }
          onChange={(event) =>
            onSave({
              ...preferences,
              meetings:
                event.target.value === "inherit"
                  ? null
                  : withPrimary({ order: preferences.meetings ?? [], value: event.target.value }),
            })
          }
        >
          <option value="inherit">Same as dictation</option>
          {choices.map((choice) => (
            <option key={choiceValue(choice)} value={choiceValue(choice)}>
              {choiceName(choice)}
            </option>
          ))}
        </Select>
      </label>
      <label className="flex items-start gap-2 text-meta text-ink-2">
        <input
          type="checkbox"
          className="mt-1"
          disabled={automatic}
          checked={preferences.microphones.some((choice) => choice.kind === "system")}
          onChange={(event) =>
            onSave({
              ...preferences,
              microphones: event.target.checked
                ? [...preferences.microphones, { kind: "system" }]
                : preferences.microphones.filter((choice) => choice.kind !== "system"),
            })
          }
        />
        <span>
          Use the system microphone if my chosen microphone can't open.
          <span className="mt-1 block text-faint text-ink-3">
            For dictation and meetings using the same microphone.
          </span>
        </span>
      </label>
      <Button size="sm" variant="ghost" onClick={onBackups}>
        Manage backup order
      </Button>
      <p className="m-0 text-faint text-ink-3">Applies when the next recording starts.</p>
    </fieldset>
  );
}
