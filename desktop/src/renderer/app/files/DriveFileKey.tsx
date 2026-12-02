// A Drive file's own key wherever a file's keys show (the chat's file card, the side pane, What
// Atlas did, Documents): Open in {app}, which opens it in the rep's browser where they are signed
// in, never Save to Drive; or, once the rep removed it from their drive, a line that says so.
import type { DriveFileView } from "../../../contract/generated";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";

/** Each provider's drive, as the rep calls it. */
export const DRIVE = { google: "Drive", microsoft: "OneDrive" } as const;

export function DriveFileKey({
  driveFile,
  removed = false,
}: {
  driveFile: DriveFileView;
  /** Atlas last found it removed from the rep's drive. */
  removed?: boolean;
}) {
  if (removed)
    return (
      <span className="flex-none text-faint text-ink-3">
        Removed from your {DRIVE[driveFile.provider]}
      </span>
    );
  return (
    <Button
      variant="ghost"
      size="sm"
      className="flex-none"
      onClick={() => window.atlas.links.openDriveFile(driveFile.link)}
    >
      <Icon name="browser" size="xs" />
      Open in {driveFile.app}
    </Button>
  );
}
