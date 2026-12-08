/** What a press says when the engine can't hear it while its local speech model isn't there, by
 * the voice socket's error code: the desktop's capsule and the website say the same. */
export const DOWNLOAD_FAILURES = {
  stt_preparing: "Speech is still downloading. Try again soon.",
  stt_download_broken: "The speech download broke. Atlas retries later.",
  stt_download_failed: "The speech download stopped. Check the connection.",
} as const;
