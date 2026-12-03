// Settings › Privacy › On this Mac: the Glances switch (`window.atlas.mac.glances`), on unless the
// user turns it off, saying what it reads and what it never reads. Switched on while
// Accessibility is off, Glances says it is waiting for Accessibility, with the way to System
// Settings. The permissions themselves are Settings › This Mac's. A PC has it as On this PC, off
// until the user switches it on (Windows asks for no Accessibility).
import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import type { GrantState } from "../../../preload/bridge";
import { Button } from "../../components/ui/button";
import { Switch } from "../../components/ui/switch";
import { onWindows } from "../../lib/platform";
import { Group, Row, ROWS, useKeptSwitch } from "./settings-parts";

const GLANCES_READS =
  "Reads the words in the window you're using as you move between apps and pages, so Atlas remembers what you saw. Never a picture, a password, a private window, or bank, payroll, health and sign-in pages.";

const WAITING_FOR_ACCESSIBILITY =
  "Glances is waiting for Accessibility. Turn Atlas on there in System Settings and it starts.";

export function MacPermissions() {
  const glances = useKeptSwitch("mac-glances", {
    read: () => window.atlas.mac.glances(),
    set: (on) => window.atlas.mac.switchGlances(on),
  });
  const accessibility = useAccessibility();
  if (!glances) return null;
  // A state this Mac can't read never says Glances is held.
  const waiting = glances.on && (accessibility === "denied" || accessibility === "prompt");
  const here = onWindows() ? "On this PC" : "On this Mac";
  return (
    <Group title={here}>
      <ul className={ROWS} aria-label={here}>
        <Row
          anchor="glances"
          title="Glances"
          sub={
            <>
              {GLANCES_READS}
              {waiting && (
                <span role="status" className="mt-1.5 flex flex-wrap items-center gap-2 text-ink-2">
                  {WAITING_FOR_ACCESSIBILITY}
                  <Button
                    size="sm"
                    variant="quiet"
                    aria-label="Open System Settings for Accessibility"
                    onClick={() => void window.atlas.grants.openSettings("accessibility")}
                  >
                    Open System Settings
                  </Button>
                </span>
              )}
            </>
          }
        >
          <Switch on={glances.on} label="Glances" disabled={glances.saving} onFlip={glances.flip} />
        </Row>
      </ul>
    </Group>
  );
}

/** Accessibility as macOS has it, read again whenever the window comes back into focus (the user
 * was in System Settings). */
function useAccessibility(): GrantState | null {
  const { data, refetch } = useQuery({
    queryKey: ["grants", "accessibility"],
    queryFn: async () => (await window.atlas.grants.read(["accessibility"])).accessibility,
  });
  // Coming back from another app leaves the page visible throughout, which is all Query hears.
  useEffect(() => {
    const again = () => void refetch();
    window.addEventListener("focus", again);
    return () => window.removeEventListener("focus", again);
  }, [refetch]);
  return data ?? null;
}
