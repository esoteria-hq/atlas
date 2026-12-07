// What a capsule notice says aloud: the capsule's live region and the helper's VoiceOver
// announcement.

/** A notice's words: the key it names first when it names one ("Hold ⌥ Space and speak"), else
 * its line, then its fix's key ("Atlas needs the microphone. Open Settings."). */
export function noticeWords(notice: {
  text: string;
  act?: { label: string };
  how?: "Hold" | "Tap";
  caps?: readonly string[];
}): string {
  if (notice.caps) return `${notice.how ?? "Hold"} ${notice.caps.join(" ")} ${notice.text}`;
  return notice.act ? `${notice.text} ${notice.act.label}.` : notice.text;
}
