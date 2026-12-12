import { createAudioPlayer } from "expo-audio";
import { Platform } from "react-native";
import { File, Paths } from "expo-file-system";
import { randomUUID } from "expo-crypto";
import type { VoiceMemoAudioResult } from "../../../desktop/src/contract/generated";
import type { Clip } from "./memo-player";

/** Expo copies data URLs to an unnamed temporary file on iOS. Own that file so stop can erase it. */
export function memoClip({ data }: VoiceMemoAudioResult): Clip {
  const file =
    Platform.OS === "ios"
      ? new File(Paths.cache, "memo-" + randomUUID() + ".mp3")
      : null;
  const erase = () => {
    if (file?.exists) file.delete();
  };
  try {
    file?.writeSync(data, { encoding: "base64" });
    const player = createAudioPlayer(
      file?.uri ?? "data:audio/mpeg;base64," + data,
      { allowsExternalPlayback: false, updateInterval: 250 },
    );
    let sub: { remove: () => void } | undefined;
    return {
      listen(callback) {
        sub = player.addListener("playbackStatusUpdate", callback);
      },
      play: () => player.play(),
      pause: () => player.pause(),
      seek: (seconds) => player.seekTo(seconds),
      dispose() {
        try {
          sub?.remove();
          player.pause();
        } finally {
          try {
            player.remove();
          } finally {
            erase();
          }
        }
      },
    };
  } catch {
    erase();
    throw new Error("Couldn’t open this voice memo.");
  }
}
