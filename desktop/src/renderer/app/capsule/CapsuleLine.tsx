// The capsule's line (FIX-SPEC-PILL P3): while Atlas works, the engine's Status line in the bar
// itself, beside the orb; its width eases from one line to the next. After two seconds of work a
// small `esc` keycap at its end says how to stop it.
import { useEffect, useState } from "react";
import { after } from "../../lib/timers";
import { useMeasuredWidth } from "./sheet-width";

/** The widest the line may be: with the esc keycap beside it the bar stays 380px or under (7 +
 * 22 + 9 + 288 + 9 + 31 + 14 = 380). */
export const LINE_WIDEST_PX = 288;
/** How long work runs before the `esc` keycap appears. */
export const ESC_CAP_MS = 2_000;

const fitLine = (natural: number): number => Math.min(LINE_WIDEST_PX, Math.ceil(natural) + 1);

/** One row of words in the bar, its width measured so a new line eases in. Key it by `going`. */
export function CapsuleLine({
  words,
  going,
  escNow = false,
}: {
  words: string;
  going: boolean;
  /** The keycap from the first frame (P37). */
  escNow?: boolean;
}) {
  const shown = words.replace(/…$/, "");
  const { box, mirror } = useMeasuredWidth<HTMLSpanElement>(shown, fitLine);
  const cap = useEscCap(going) || (going && escNow);
  return (
    <>
      <span className="capsule-line" aria-label="What Atlas is doing" ref={box}>
        <span className="capsule-mirror" data-line={shown} ref={mirror} aria-hidden="true" />
        <span className="capsule-line-words">{shown}</span>
      </span>
      {cap && (
        <kbd className="capsule-cap" aria-label="Esc stops Atlas">
          esc
        </kbd>
      )}
    </>
  );
}

/** Whether the `esc` keycap shows: once work has gone on ESC_CAP_MS. The caller keys the line by
 * `going`, so a press that stops going starts again with no keycap. */
function useEscCap(going: boolean): boolean {
  const [shown, setShown] = useState(false);
  useEffect(() => (going ? after(ESC_CAP_MS, () => setShown(true)) : undefined), [going]);
  return going && shown;
}

/** What Atlas heard (P10, D2): once, on release, in the line's place until the first Status line;
 * one row, its last words kept (the start gives way to a leading ellipsis), no quotation marks.
 * Read as a note, never announced. */
export function HeardLine({ words }: { words: string }) {
  return (
    <span className="capsule-line" data-heard="" role="note" aria-label={`Atlas heard: ${words}`}>
      <span className="capsule-heard-words" aria-hidden="true">
        <bdi>{words}</bdi>
      </span>
    </span>
  );
}
