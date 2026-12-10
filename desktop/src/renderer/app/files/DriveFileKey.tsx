// A Drive file's own key wherever a file's keys show: Open in {app}, in the user's browser.
import type { DriveFileView } from "../../../contract/generated";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";

export const DRIVE = { google: "Drive", microsoft: "OneDrive" } as const;

export function DriveFileKey({
  driveFile,
  removed = false,
}: {
  driveFile: DriveFileView;
  removed?: boolean | undefined;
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
