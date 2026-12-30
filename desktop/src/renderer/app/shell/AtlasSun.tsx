// Atlas over the page. While nobody is talking to them the orb is its sun, and its moon at night:
// it stands where the hour puts it (components/orb/SunWay.tsx), what may be said to them floats
// beside it, and the page's box unfolds from it (components/ask-float.tsx).
import { useStore } from "@nanostores/react";
import { OrbSeat } from "../../components/orb/OrbSeat";
import { $inAir, $perch } from "../../components/orb/orb-air";
import { sunLayer } from "../../components/orb/sun-layer";
import { Keycap } from "../../components/ui/keycap";
import { $boxesWaiting, $boxHost, $saysHost } from "../../store/atlas-box";
import { $seated } from "../../store/orb-seat";
import { onPcKeyboard } from "../../lib/platform";

export function AtlasSun({ onReach }: { onReach: () => void }) {
  const waiting = useStore($boxesWaiting);
  const up = useStore($seated) === "sun";
  const held = useStore($inAir) === "held";
  return (
    <>
      <div
        ref={sunLayer}
        data-atlas-sun=""
        data-up={up || undefined}
        data-held={held || undefined}
        className="atlas-sun no-drag"
      >
        <span aria-hidden="true" className="sun-glow" />
        <OrbSeat kind="sun" className="sun-seat" />
        <div ref={(node) => $saysHost.set(node)} className="sun-says">
          {waiting === 0 && (
            <button type="button" data-raw="chip" onClick={onReach} className="sun-say">
              Search or ask
              <Keycap>{onPcKeyboard() ? "Ctrl K" : "⌘K"}</Keycap>
            </button>
          )}
        </div>
      </div>
      <div ref={(node) => $boxHost.set(node)} className="ask-host" />
      <Perch />
    </>
  );
}

/** Where the user set Atlas down, over whatever page they are on. */
function Perch() {
  const at = useStore($perch);
  if (!at) return null;
  return (
    <span
      className="orb-perch"
      style={{
        left: `clamp(24px, ${at.x * 100}vw, calc(100vw - 24px))`,
        top: `clamp(24px, ${at.y * 100}vh, calc(100vh - 24px))`,
      }}
    >
      <OrbSeat kind="perch" />
    </span>
  );
}
