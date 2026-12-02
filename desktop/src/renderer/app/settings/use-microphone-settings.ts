// Reads and commits microphone settings through the desktop bridge; failed writes keep the view.
import { useEffect, useRef, useState } from "react";
import type { AudioInputs, AudioPreferences } from "../../../shared/audio-preferences";
import type { AtlasBridge } from "../../../preload/bridge";
import { attempt } from "../../lib/attempt";

export function useMicrophoneSettings(audio: NonNullable<AtlasBridge["audio"]>) {
  const [preferences, setPreferences] = useState<AudioPreferences | null>(null);
  const [inputs, setInputs] = useState<AudioInputs>({ kind: "unavailable" });
  const [message, setMessage] = useState("");
  const [saving, setSaving] = useState(false);
  const busy = useRef(false);
  // eslint-disable-next-line effect-reads/no-restricted-syntax -- the saved choices start the form the user then edits
  useEffect(() => {
    let here = true;
    void Promise.all([
      audio.read(),
      audio.inputs().catch((): AudioInputs => ({ kind: "unavailable" })),
    ]).then(
      ([prefs, devices]) => {
        if (here) {
          setPreferences(prefs);
          setInputs(devices);
        }
      },
      () => {
        if (here) setMessage("Couldn't read microphone choices. Open Settings again to retry.");
      },
    );
    return () => {
      here = false;
    };
  }, [audio]);
  const refresh = () => {
    void audio.inputs().then(setInputs, () => setInputs({ kind: "unavailable" }));
  };
  const save = async (next: AudioPreferences): Promise<boolean> => {
    if (busy.current) return false;
    busy.current = true;
    setSaving(true);
    setMessage("");
    const saved = await attempt(
      audio.choose(next).then(async (problem) => {
        if (problem) {
          setMessage(problem);
          return false;
        }
        setPreferences(await audio.read());
        setMessage("Microphone choices saved. They apply to your next recording.");
        return true;
      }),
    );
    if (!saved.ok) setMessage("Couldn't confirm your microphone choices were saved. Try again.");
    busy.current = false;
    setSaving(false);
    return saved.ok && saved.value;
  };
  return {
    preferences,
    inputs,
    message,
    saving,
    refresh,
    save,
    clearMessage: () => setMessage(""),
  };
}
