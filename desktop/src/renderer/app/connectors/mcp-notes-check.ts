// What Atlas does with a hosted app on its own: a Meeting-notes app (its catalog entry's
// `checks_meeting_notes`) is checked after outside meetings Atlas didn't record, so the meeting
// can be written up from its notes; any other app is used only within the user's requests.
import type { McpPresetView } from "../../../contract/generated";

type Preset = Pick<McpPresetView, "name" | "checks_meeting_notes">;

/** The sentence a Meeting-notes app's setup and Manage drawer say; null for any other app. */
export function notesCheck(preset: Preset | undefined): string | null {
  return preset?.checks_meeting_notes
    ? `After an outside meeting Atlas didn't record, it checks ${preset.name} for your notes so it can write the meeting up.`
    : null;
}
