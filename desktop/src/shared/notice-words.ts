// What a capsule notice says aloud, in one place: the capsule's live region (renderer
// app/capsule/Capsule.tsx) and the helper's announcement for VoiceOver (main/capsule.ts), which
// is heard while focus stays in the user's app, as the capsule never takes focus.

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
