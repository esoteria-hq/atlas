// What Needs you suggests saying to Atlas, floating beside them over the page.
import { useStore } from "@nanostores/react";
import { createPortal } from "react-dom";
import type { Need } from "../../api/needs";
import { useSaid } from "../../components/say";
import { $saysHost } from "../../store/atlas-box";
import { useReachNow } from "../../store/reach";
import type { SaidAs } from "../../store/say";
import { showNext } from "./tray-motion";

/** "Show me the next one", said or pressed: it goes round everything that waits, in the order the
 * tray holds it, what stops Atlas first. */
export function SayNext({ items }: { items: readonly Need[] }) {
  if (items.filter((need) => !need.leaving).length < 2) return null;
  return (
    <SunSay
      words="Show me the next one"
      run={showNext}
      effect="goes"
      doing="Showing the next one"
    />
  );
}

export function SunSay({ words, run, ...said }: { words: string; run: () => void } & SaidAs) {
  const beside = useStore($saysHost);
  const offline = useReachNow() === "offline";
  useSaid(offline ? [] : [{ words, run, ...said }]);
  if (!beside || offline) return null;
  return createPortal(
    <button type="button" data-raw="chip" onClick={run} className="sun-say need-say">
      <span className="min-w-0 truncate">{words}</span>
    </button>,
    beside,
  );
}
