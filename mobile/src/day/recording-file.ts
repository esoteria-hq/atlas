export function recordingName(saved: string | null, cache: string) {
  if (!saved) return null;
  try {
    const uri: unknown = JSON.parse(saved)?.uri;
    const prefix = cache.replace(/\/?$/, "/") + "ExpoAudio/";
    if (typeof uri !== "string" || !uri.startsWith(prefix)) return null;
    const name = uri.slice(prefix.length);
    return /^recording-[a-f0-9-]{36}\.m4a$/i.test(name) ? name : null;
  } catch {
    return null;
  }
}
