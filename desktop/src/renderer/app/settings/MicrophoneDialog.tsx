// Explicit Done/Cancel keeps browsing microphones separate from saving a new recording policy.
import type { AudioInputs, AudioPreferences } from "../../../shared/audio-preferences";
import { Button } from "../../components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "../../components/ui/dialog";
import {
  availableChoices,
  choiceName,
  choiceValue,
  primaryChoice,
  withPrimary,
} from "./microphone-choices";
import { MicrophoneOrder } from "./MicrophoneOrder";

export function MicrophoneDialog({
  kind,
  draft,
  inputs,
  saving,
  message,
  onDraft,
  onClose,
  onSave,
}: {
  kind: "microphone" | "backups";
  draft: AudioPreferences;
  inputs: AudioInputs;
  saving: boolean;
  message: string;
  onDraft(next: AudioPreferences): void;
  onClose(): void;
  onSave(): Promise<void>;
}) {
  const choices = availableChoices({ inputs, saved: draft.microphones });
  const names =
    inputs.kind === "ready" ? [...new Set(inputs.devices.map((device) => device.name))] : null;
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !saving) onClose();
      }}
    >
      <DialogContent className="inset-x-0 top-[15vh] mx-auto flex max-h-[70vh] w-[min(520px,calc(100vw-32px))] flex-col gap-4 overflow-y-auto rounded-paper-2 bg-paper p-5 shadow-pop">
        <DialogTitle className="m-0 font-display text-title">
          {kind === "microphone" ? "Choose a microphone" : "Microphone backup order"}
        </DialogTitle>
        <p className="m-0 text-meta text-ink-2">Changes apply to your next recording.</p>
        <fieldset disabled={saving} className="m-0 flex flex-col gap-3 border-0 p-0">
          {kind === "microphone" ? (
            choices.map((choice) => (
              <label
                key={choiceValue(choice)}
                className="flex cursor-pointer items-center gap-3 rounded-paper border border-hair p-3 text-meta"
              >
                <input
                  type="radio"
                  name="microphone"
                  value={choiceValue(choice)}
                  checked={choiceValue(primaryChoice(draft.microphones)) === choiceValue(choice)}
                  onChange={() =>
                    onDraft({
                      ...draft,
                      microphones: withPrimary({
                        order: draft.microphones,
                        value: choiceValue(choice),
                      }),
                    })
                  }
                />
                <span>
                  {choiceName(choice)}
                  {choice.kind === "device" && names !== null && !names.includes(choice.name)
                    ? " (not connected)"
                    : ""}
                </span>
              </label>
            ))
          ) : (
            <BackupOrders draft={draft} names={names} onDraft={onDraft} />
          )}
        </fieldset>
        {inputs.kind === "unavailable" && (
          <p role="status" className="m-0 text-faint text-ink-3">
            Can't list microphones right now. Saved choices are kept.
          </p>
        )}
        <p className="m-0 text-faint text-ink-3">
          Microphones with identical names cannot be distinguished.
        </p>
        {message && (
          <p role="status" className="m-0 text-meta text-ink-2">
            {message}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button size="sm" disabled={saving} onClick={onClose}>
            Cancel
          </Button>
          <Button
            keepWidth
            size="sm"
            variant="primary"
            disabled={saving}
            onClick={() => void onSave()}
          >
            {saving ? "Saving…" : "Done"}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function BackupOrders({
  draft,
  names,
  onDraft,
}: {
  draft: AudioPreferences;
  names: string[] | null;
  onDraft(next: AudioPreferences): void;
}) {
  return (
    <>
      <p className="m-0 text-meta text-ink-2">Atlas tries these microphones from the top.</p>
      <MicrophoneOrder
        label="Dictate and Compose"
        order={draft.microphones}
        names={names}
        onChange={(microphones) => onDraft({ ...draft, microphones })}
      />
      <label className="text-meta">
        <input
          type="checkbox"
          checked={draft.meetings === null}
          onChange={(event) =>
            onDraft({ ...draft, meetings: event.target.checked ? null : [...draft.microphones] })
          }
        />{" "}
        Use the same microphones for meetings
      </label>
      {draft.meetings !== null && (
        <MicrophoneOrder
          label="meeting"
          order={draft.meetings}
          names={names}
          onChange={(meetings) => onDraft({ ...draft, meetings })}
        />
      )}
    </>
  );
}
