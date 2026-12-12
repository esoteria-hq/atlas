import type { RecordingRegisterParams } from "../../../desktop/src/contract/generated";
import { clientHeaders } from "../../../desktop/src/shared/client-version";
import type { Credentials } from "../connection";

export async function upload(
  profile: Credentials,
  take: RecordingRegisterParams,
  bytes: Uint8Array<ArrayBuffer>,
  register: (take: RecordingRegisterParams) => Promise<string>,
  send: typeof fetch = fetch,
) {
  const id = await register(take);
  const response = await send(
    profile.serverUrl +
      "/recordings/" +
      encodeURIComponent(take.recording_id) +
      "/audio",
    {
      method: "PUT",
      headers: { ...clientHeaders(profile.token), "Content-Type": "audio/mp4" },
      body: bytes,
      redirect: "error",
    },
  );
  if (!response.ok)
    throw new Error(
      "Atlas couldn’t save this recording. Keep it here and try again.",
    );
  const receipt = await response.json();
  if (receipt?.recording_id !== take.recording_id || receipt.stored !== true)
    throw new Error("Atlas hasn’t confirmed this upload. Try again.");
  return id;
}
