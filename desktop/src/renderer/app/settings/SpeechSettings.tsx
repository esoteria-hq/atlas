// Settings › Voice and keys: speech-to-text status and Vault-sealed Deepgram key for self-hosted
// profiles (required on Windows, where local Parakeet has no native runtime).
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import type { SpeechSettingsView } from "../../../contract/generated";
import { AlreadyDone, type EngineClient } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { kept } from "../../api/page-copy";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { FIELD, Group, notSaved, Row, ROWS, useOneChange } from "./settings-parts";

export const SPEECH_KEY = ["speech"] as const;

const speechQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: SPEECH_KEY,
    queryFn: () => engine.request("speech.get", {}),
    ...kept,
  });

function speechSummary(view: SpeechSettingsView): string {
  if (view.deepgram_key_set || view.model === "deepgram-nova-3") return "Active: Deepgram Nova-3";
  if (!view.local_supported) return "Add a Deepgram key to use speech on this computer";
  if (view.local_state === "downloading") return "Downloading local speech model…";
  if (view.local_state === "ready") return "Active: on this computer (Parakeet v3)";
  return "On this computer (downloads on first use)";
}

export function SpeechSettings() {
  const engine = useEngine();
  const queries = useQueryClient();
  const read = useQuery(speechQuery(engine));
  const { one, locked } = useOneChange();
  const [keyInput, setKeyInput] = useState("");
  const view = read.data;
  if (!view || view.hosted) return null;

  async function save(event: FormEvent) {
    event.preventDefault();
    const trimmed = keyInput.trim();
    if (!trimmed) return;
    const done = await one(engine.once("speech.save_key", { key: trimmed }));
    if (!done.ok) {
      toast(notSaved(done.error, { refusals: true }));
      return;
    }
    setKeyInput("");
    if (done.value instanceof AlreadyDone) {
      await queries.invalidateQueries({ queryKey: SPEECH_KEY, exact: true });
    } else {
      queries.setQueryData<SpeechSettingsView>(SPEECH_KEY, done.value);
    }
  }

  async function remove() {
    const done = await one(engine.once("speech.remove_key", {}));
    if (!done.ok) {
      toast(notSaved(done.error, { refusals: true }));
      return;
    }
    if (done.value instanceof AlreadyDone) {
      await queries.invalidateQueries({ queryKey: SPEECH_KEY, exact: true });
    } else {
      queries.setQueryData<SpeechSettingsView>(SPEECH_KEY, done.value);
    }
  }

  return (
    <Group anchor="keys-speech" title="Speech recognition" sub={speechSummary(view)}>
      <form onSubmit={(event) => void save(event)}>
        <ul className={ROWS}>
          <Row
            title="Deepgram API key"
            sub={
              view.deepgram_key_set
                ? "Sealed with your Vault key. Used for Dictate, Compose, and meetings."
                : view.local_supported
                  ? "Optional cloud speech instead of local Parakeet."
                  : "Required for Dictate, Compose, and meetings on Windows."
            }
          >
            <div className="flex flex-wrap items-center justify-end gap-2">
              <input
                type="password"
                aria-label="Deepgram API key"
                placeholder={view.deepgram_key_set ? "Saved (paste to replace)" : "Paste key"}
                className={FIELD}
                value={keyInput}
                disabled={locked}
                onChange={(event) => setKeyInput(event.target.value)}
              />
              <Button
                type="submit"
                variant="primary"
                size="sm"
                disabled={locked || !keyInput.trim()}
              >
                Save key
              </Button>
              {view.deepgram_key_set && (
                <Button
                  type="button"
                  variant="quiet"
                  size="sm"
                  disabled={locked}
                  onClick={() => void remove()}
                >
                  Remove key
                </Button>
              )}
            </div>
          </Row>
        </ul>
      </form>
    </Group>
  );
}
