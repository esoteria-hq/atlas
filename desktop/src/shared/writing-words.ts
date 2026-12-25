// What a writing card says: drawn in the capsule, and spoken by VoiceOver from main, which the
// capsule's own window can't reach.
import type { CapsuleView } from "../preload/bridge";

type Writing = Extract<CapsuleView, { kind: "writing" }>;

export function writingHeading({ app, stage, replace, notice }: Writing): string {
  switch (stage) {
    case "review":
      return `${replace ? "Replace selection" : "Insert"} in ${app}?`;
    case "held":
      return app ? `Text for ${app}` : "Your text";
    case "uncertain":
      return `Change unconfirmed in ${app}`;
    case "working":
      return `${notice ?? "Writing…"} · ${app}`;
    case "undo":
      return `${replace ? "Replaced selection" : "Inserted"} in ${app}`;
    case "restored":
      return `Restored in ${app}`;
  }
}

export function writingExplanation(view: Writing): string | undefined {
  if (view.stage === "held")
    return view.notice ?? "Nothing was inserted. Copy the words to keep them.";
  if (view.stage === "uncertain") return view.notice ?? "Check the app before trying again.";
  if (view.stage === "review") return view.notice;
  return undefined;
}

export function writingStatus(view: Writing): string {
  const detail = writingExplanation(view);
  const title = writingHeading(view);
  return detail ? `${title}${title.endsWith("?") ? "" : "."} ${detail}` : title;
}
