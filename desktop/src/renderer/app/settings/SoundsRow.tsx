// Sounds, as one row in Voice and keys' Sound box, under the microphone (FIX-SPEC-PILL P14): the
// short tones a press makes (`window.atlas.audio`, main/audio-settings.ts), on by default, the
// user's to silence. It hides at the website, which has no capsule.
import { Switch } from "../../components/ui/switch";
import { Row, useKeptSwitch } from "./settings-parts";

export function SoundsRow() {
  const audio = window.atlas.audio;
  const sounds = useKeptSwitch(
    "capsule-sounds",
    audio && { read: () => audio.sounds(), set: (on) => audio.setSounds(on) },
  );
  if (!sounds) return null;
  return (
    <ul className="m-0 list-none p-0">
      <Row anchor="sounds" title="Sounds" sub="A short tone when Atlas starts and stops listening.">
        <Switch on={sounds.on} label="Sounds" disabled={sounds.saving} onFlip={sounds.flip} />
      </Row>
    </ul>
  );
}
