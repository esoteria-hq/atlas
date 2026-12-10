// Resolve the saved microphone order against fresh browser devices for each short take.
import type { MicrophoneChoice } from "../../../shared/audio-preferences";

/** A named device never silently falls back to an unlisted microphone. */
export async function openMicrophone({
  order,
  active,
}: {
  order: readonly MicrophoneChoice[];
  active(): boolean;
}): Promise<MediaStream> {
  const media = navigator.mediaDevices;
  let devices: readonly MediaDeviceInfo[] | null | undefined;
  for (const choice of order) {
    if (!active()) throw new Error("capture_cancelled");
    let deviceId: string | undefined;
    if (choice.kind === "device") {
      if (devices === undefined) devices = await listMicrophones({ media, active });
      if (!active()) throw new Error("capture_cancelled");
      deviceId = devices ? namedMicrophone(devices, choice.name) : undefined;
      if (!deviceId) continue;
    }
    if (!active()) throw new Error("capture_cancelled");
    try {
      return await media.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          ...(deviceId && { deviceId: { exact: deviceId } }),
        },
      });
    } catch (error) {
      if (permissionDenied(error)) throw error;
    }
  }
  throw new Error("no_microphone");
}

function permissionDenied(error: unknown): boolean {
  return error instanceof Error && ["NotAllowedError", "SecurityError"].includes(error.name);
}

async function listMicrophones({
  media,
  active,
}: {
  media: MediaDevices;
  active(): boolean;
}): Promise<readonly MediaDeviceInfo[] | null> {
  try {
    let devices = await media.enumerateDevices();
    if (!active()) return [];
    if (
      devices.some((device) => device.kind === "audioinput") &&
      !devices.some((device) => device.kind === "audioinput" && device.label)
    ) {
      const permission = await media.getUserMedia({ audio: true });
      permission.getTracks().forEach((track) => track.stop());
      if (!active()) return [];
      devices = await media.enumerateDevices();
    }
    return devices;
  } catch (error) {
    if (permissionDenied(error)) throw error;
    return null;
  }
}

function namedMicrophone(devices: readonly MediaDeviceInfo[], name: string): string | undefined {
  const matches = devices.filter(
    (device) =>
      device.kind === "audioinput" &&
      device.deviceId !== "default" &&
      device.deviceId !== "communications" &&
      device.label === name,
  );
  return matches.length === 1 ? matches[0]?.deviceId : undefined;
}
