// The capsule's line: while Atlas works, the engine's Status line in the bar beside the orb.
import { useEffect, useState } from "react";
import { after } from "../../lib/timers";
import { useMeasuredWidth } from "./sheet-width";

export const LINE_WIDEST_PX = 288;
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

function useEscCap(going: boolean): boolean {
  const [shown, setShown] = useState(false);
  useEffect(() => (going ? after(ESC_CAP_MS, () => setShown(true)) : undefined), [going]);
  return going && shown;
}

export function HeardLine({ words }: { words: string }) {
  return (
    <span className="capsule-line" data-heard="" role="note" aria-label={`Atlas heard: ${words}`}>
      <span className="capsule-heard-words" aria-hidden="true">
        <bdi>{words}</bdi>
      </span>
    </span>
  );
}
