// The one place Atlas reads the microphone's switch and shows macOS's microphone prompt: each ask
// while one is up joins it, as two prompts at once each showed and only the first answer counted.
import { systemPreferences } from "electron";

let asking: Promise<boolean> | null = null;

type MicrophoneStatus = ReturnType<typeof systemPreferences.getMediaAccessStatus>;

/** The microphone's switch as macOS or Windows reports it; "unknown" on Linux, where Electron has
 * no such call. */
export function microphoneStatus(): MicrophoneStatus {
  if (!systemPreferences.getMediaAccessStatus) return "unknown";
  return systemPreferences.getMediaAccessStatus("microphone");
}

/** Shows macOS's microphone prompt, or joins the one showing; resolves to whether it was allowed.
 * Off a Mac there is no prompt: it says whether the microphone is allowed now. */
export function askMicrophone(): Promise<boolean> {
  if (process.platform !== "darwin") return Promise.resolve(microphoneStatus() === "granted");
  asking ??= systemPreferences.askForMediaAccess("microphone").finally(() => {
    asking = null;
  });
  return asking;
}
