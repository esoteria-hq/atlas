// Settings › Voice and keys: Speech-to-text group showing the active speech backend and optional
// Deepgram API key stored sealed on the engine.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import type { SpeechView } from "../../../contract/generated";
import { answerOf } from "../../api";
import { useEngine } from "../../api/engine-context";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { FIELD, Group, NOTE, Row, ROWS, VALUE, notSaved, useOneChange } from "./settings-parts";

const SPEECH_KEY = ["speech"] as const;

function speechSummary(view: SpeechView): string {
  if (!view.local_supported && view.active_id === "parakeet-tdt-0.6b-v3") {
    return "Local speech is unavailable on this computer. Add a Deepgram key here or an AI key in Settings › Language for Dictate and meetings.";
  }
  if (!view.local_supported && view.active_id === "openai-transcribe") {
    return "Using your saved AI key automatically. Add a Deepgram key for live streaming dictation.";
  }
  if (view.deepgram_source === "env") {
    return "Deepgram key loaded from the engine's environment.";
  }
  if (view.deepgram_source === "saved") {
    return "Using your saved Deepgram API key.";
  }
  return "Transcribing speech locally on this engine.";
}

export function SpeechSettingsGroup() {
  const engine = useEngine();
  const queries = useQueryClient();
  const { one, locked } = useOneChange();
  const [draft, setDraft] = useState("");

  const read = useQuery({
    queryKey: SPEECH_KEY,
    queryFn: () => engine.request("speech.get", {}),
  });
  const view = read.data;
  if (!view) return null;

  const save = async (event: FormEvent) => {
    event.preventDefault();
    const key = draft.trim();
    if (!key) return;
    const done = await one(engine.once("speech.save_deepgram_key", { key }).then(answerOf));
    if (!done.ok) {
      toast(notSaved(done.error));
      return;
    }
    setDraft("");
    queries.setQueryData(SPEECH_KEY, done.value);
    toast("Deepgram API key saved.");
  };

  const remove = async () => {
    const done = await one(engine.once("speech.remove_deepgram_key", {}).then(answerOf));
    if (!done.ok) {
      toast(notSaved(done.error));
      return;
    }
    queries.setQueryData(SPEECH_KEY, done.value);
    toast("Deepgram API key removed.");
  };

  return (
    <Group title="Speech to text">
      <ul className={ROWS}>
        <Row title="Transcription" sub={speechSummary(view)}>
          <span className={VALUE}>
            {!view.local_supported && view.active_id === "parakeet-tdt-0.6b-v3"
              ? "Needs a key"
              : view.active_name}
          </span>
        </Row>
        <Row
          title="Deepgram API key"
          sub={
            view.deepgram_source === "env"
              ? "Set in the engine's environment."
              : view.deepgram_source === "saved"
                ? "Saved sealed in your profile. Enter a new key to replace it."
                : "Optional cloud transcription for live Dictate, Compose, and meetings."
          }
        >
          {view.deepgram_source === "env" ? (
            <span className={VALUE}>From environment</span>
          ) : (
            <form
              onSubmit={(event) => void save(event)}
              className="flex flex-wrap items-center gap-2"
            >
              <input
                type="password"
                aria-label="Deepgram API key"
                autoComplete="off"
                spellCheck={false}
                placeholder={view.deepgram_source === "saved" ? "Replace saved key" : "Enter key"}
                value={draft}
                disabled={locked}
                onChange={(event) => setDraft(event.target.value)}
                className={FIELD}
              />
              <Button type="submit" size="sm" disabled={locked || !draft.trim()}>
                Save
              </Button>
              {view.deepgram_source === "saved" && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={locked}
                  onClick={() => void remove()}
                >
                  Remove
                </Button>
              )}
            </form>
          )}
        </Row>
      </ul>
      {!view.local_supported && !view.openai_available && view.deepgram_source === null && (
        <p className={NOTE}>
          You can also add your own AI key in Settings › Language for automatic speech fallback.
        </p>
      )}
    </Group>
  );
}
