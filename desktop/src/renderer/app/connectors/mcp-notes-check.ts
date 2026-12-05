// What Atlas does with a hosted app on its own: a Meeting-notes app is checked after outside
// meetings.
import type { McpPresetView } from "../../../contract/generated";

type Preset = Pick<McpPresetView, "name" | "checks_meeting_notes">;

export function notesCheck(preset: Preset | undefined): string | null {
  return preset?.checks_meeting_notes
    ? `After an outside meeting Atlas didn't record, it checks ${preset.name} for your notes so it can write the meeting up.`
    : null;
}
