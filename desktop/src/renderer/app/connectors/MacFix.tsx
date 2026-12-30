// The keys that let Atlas back into a Mac app.
import { useIsFetching, useQueryClient } from "@tanstack/react-query";
import type { MacConnectorState } from "../../../preload/bridge";
import { MAC_APPS_KEY, macAppWords } from "../../api/local-connectors";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { onMac } from "../../lib/platform";

/**
 * A Mac app macOS keeps out: its System Settings page, then Reopen Atlas where a running app
 * doesn't get Full Disk Access.
 */
export function MacFix({
  app,
  lead,
  label,
  opened,
  onOpened,
  together = false,
}: {
  app: MacConnectorState;
  lead: boolean;
  label: string;
  opened: boolean;
  onOpened: () => void;
  together?: boolean;
}) {
  const queries = useQueryClient();
  const checking = useIsFetching({ queryKey: MAC_APPS_KEY }) > 0;
  const reopens = macAppWords(app.connector).reopens;
  const open = onMac() ? (
    <Button
      variant={lead ? "primary" : "quiet"}
      size="sm"
      data-main-key={lead ? "" : undefined}
      aria-label={`Open System Settings for ${label}`}
      onClick={() => {
        void window.atlas.mac.openSettings(app.connector);
        onOpened();
      }}
    >
      Open settings
    </Button>
  ) : null;
  const after = (variant: "primary" | "quiet") =>
    reopens ? (
      <Button variant={variant} size="sm" onClick={() => void window.atlas.mac.reopen()}>
        <Icon name="repeat" size="xs" />
        Reopen Atlas
      </Button>
    ) : (
      <Button
        variant={variant}
        size="sm"
        disabled={checking}
        onClick={() => void queries.invalidateQueries({ queryKey: MAC_APPS_KEY })}
      >
        {checking ? "Checking" : "Check again"}
      </Button>
    );
  if (!open) return after(lead ? "primary" : "quiet");
  if (together) {
    return (
      <>
        {open}
        {(reopens || opened) && after("quiet")}
      </>
    );
  }
  return opened ? after(lead ? "primary" : "quiet") : open;
}
