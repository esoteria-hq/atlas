// Voice and keys' Sound group: the microphone, the rows Settings hands in, and Advanced audio.
import { type ReactNode, useState } from "react";
import type { AudioPreferences } from "../../../shared/audio-preferences";
import type { AtlasBridge } from "../../../preload/bridge";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { MicrophoneDialog } from "./MicrophoneDialog";
import { AdvancedAudio } from "./AdvancedAudio";
import {
  availableChoices,
  choiceName,
  choiceValue,
  primaryChoice,
  withPrimary,
} from "./microphone-choices";
import { BOX, Group } from "./settings-parts";
import { useMicrophoneSettings } from "./use-microphone-settings";

type Editor = { kind: "closed" } | { kind: "microphone" | "backups"; draft: AudioPreferences };
export function MicrophoneSettings({
  more,
}: {
  /** The rows under the microphone's in the box: Sounds. */
  more?: ReactNode;
}) {
  return window.atlas.audio ? (
    <Group title="Audio">
      <Choices audio={window.atlas.audio} more={more} />
    </Group>
  ) : null;
}
function Choices({ audio, more }: { audio: NonNullable<AtlasBridge["audio"]>; more: ReactNode }) {
  const state = useMicrophoneSettings(audio);
  const [advanced, setAdvanced] = useState(false);
  const [editor, setEditor] = useState<Editor>({ kind: "closed" });
  const { preferences, inputs, saving, message } = state;
  const open = (kind: "microphone" | "backups") => {
    if (!preferences || saving) return;
    state.clearMessage();
    state.refresh();
    setEditor({ kind, draft: preferences });
  };
  const defaultName =
    inputs.kind === "ready" ? inputs.devices.find((device) => device.isDefault)?.name : undefined;
  const primary = preferences ? primaryChoice(preferences.microphones) : null;
  const choices = preferences ? availableChoices({ inputs, saved: preferences.microphones }) : [];
  const using = primary?.kind === "system" ? defaultName : undefined;
  return (
    <div className="flex flex-col gap-2.5">
      <div className={BOX}>
        <section
          aria-label="Microphone"
          data-ui-anchor="microphone"
          className="flex min-h-[52px] flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3"
        >
          <span className="flex min-w-[160px] flex-1 flex-col gap-0.5">
            <h4 className="m-0 text-body font-medium text-ink">Microphone</h4>
            <span className="text-faint text-ink-3">
              {[using, preferences?.meetings === null ? null : "Meetings use their own"]
                .filter(Boolean)
                .join(" · ") || "For dictation and meetings"}
            </span>
          </span>
          {preferences && primary ? (
            <select
              aria-label="Microphone"
              data-ui-anchor="microphone-choice"
              disabled={saving}
              value={choiceValue(primary)}
              onChange={(event) =>
                void state.save({
                  ...preferences,
                  microphones: withPrimary({
                    order: preferences.microphones,
                    value: event.target.value,
                  }),
                })
              }
              className="max-w-[240px] cursor-pointer rounded-paper bg-paper px-3 py-1.5 text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-hair)] outline-none focus-visible:outline-2 focus-visible:outline-ink disabled:opacity-60"
            >
              {choices.map((choice) => (
                <option key={choiceValue(choice)} value={choiceValue(choice)}>
                  {choiceName(choice)}
                </option>
              ))}
            </select>
          ) : (
            <span className="text-meta text-ink-3">Reading microphones…</span>
          )}
        </section>
        {more}
      </div>
      <div className="flex flex-col items-start gap-2.5">
        <Button
          size="sm"
          variant="quiet"
          aria-expanded={advanced}
          aria-controls="advanced-audio"
          onClick={() => setAdvanced(!advanced)}
        >
          Advanced audio
          <Icon name="chev" size="xs" className={advanced ? "rotate-90" : ""} />
        </Button>
        {advanced && preferences && (
          <AdvancedAudio
            preferences={preferences}
            inputs={inputs}
            saving={saving}
            onSave={(next) => void state.save(next)}
            onBackups={() => open("backups")}
          />
        )}
      </div>
      {message && editor.kind === "closed" && (
        <p role="status" className="m-0 text-faint text-ink-2">
          {message}
        </p>
      )}
      {editor.kind !== "closed" && (
        <MicrophoneDialog
          kind={editor.kind}
          draft={editor.draft}
          inputs={inputs}
          saving={saving}
          message={message}
          onDraft={(draft) => setEditor({ ...editor, draft })}
          onClose={() => {
            if (!saving) {
              setEditor({ kind: "closed" });
              state.clearMessage();
            }
          }}
          onSave={async () => {
            if (await state.save(editor.draft)) setEditor({ kind: "closed" });
          }}
        />
      )}
    </div>
  );
}
