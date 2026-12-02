// window.atlas.audio: this computer's microphones, the user's order of them, and the Sounds
// switch. Main answers in main/audio-settings.ts (`startAudioSettings`).
import type { AudioInputs, AudioPreferences } from "../../shared/audio-preferences";
import { edge, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** Local audio devices and preferences; unavailable on the website. */
    audio?: {
      read(): Promise<AudioPreferences>;
      inputs(): Promise<AudioInputs>;
      choose(preferences: AudioPreferences): Promise<string | null>;
      /** Whether a press makes its sounds (P14's Sounds switch): on by default. */
      sounds(): Promise<boolean>;
      /** Switches them; resolves with whether they are on now. */
      setSounds(on: boolean): Promise<boolean>;
    };
  }
}

export const audioEdge = edge("audio", {
  read: invoke("atlas:audio-read"),
  inputs: invoke("atlas:audio-inputs"),
  choose: invoke("atlas:audio-choose", 1),
  sounds: invoke("atlas:audio-sounds"),
  setSounds: invoke("atlas:audio-set-sounds", 1),
});
