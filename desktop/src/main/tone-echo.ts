export const TONE_ECHO_MS = 1_200;

export function withoutToneEcho(pcm: Int16Array): Int16Array {
  return pcm;
}
