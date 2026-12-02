// Grok Bot's "Waiting for permission on <Mac>" card, under the step of a Mac tool macOS keeps Atlas
// out of: what to allow, and on the Mac in question Open settings (and, for Full Disk Access, which
// takes hold only when Atlas opens again, Reopen Atlas); for Files' folders, Allow, which brings up
// macOS's own prompt for each folder. The step carries on by itself once the
// Mac lets Atlas in (`atlas/tools/on_the_mac.py`); the card goes with its wait.
import { useThisDevice } from "../../lib/this-device";
import type { MacPermissionWait } from "../../../contract/generated";
import { CardFrame, CardHead, CardHeading } from "../../components/card-frame";
import { Button } from "../../components/ui/button";

/** What macOS has to allow, as the card names it; Automation for the app the tool controls. */
function needed({ permission, connector }: MacPermissionWait): string {
  switch (permission) {
    case "full_disk_access":
      return "Full Disk Access";
    case "automation":
      return `Automation for ${connector === "apple_mail" ? "Mail" : "Notes"}`;
    case "files_and_folders":
      return "to get into your folders";
    case "contacts":
      return "Contacts access";
    default: {
      const _exhaustive: never = permission;
      return _exhaustive;
    }
  }
}

export function MacPermissionCard({ wait }: { wait: MacPermissionWait }) {
  const here = useThisDevice() === wait.device_id;
  const heading = `Waiting for permission on ${wait.device_name}`;
  const reopens = wait.permission === "full_disk_access";
  // macOS has a prompt for each folder, and shows it only when Atlas asks: so the card asks.
  const asks = wait.permission === "files_and_folders";
  return (
    <CardFrame label={heading}>
      <CardHead icon="lock" kind="Permission" />
      <CardHeading>{heading}</CardHeading>
      <p className="m-0 text-body text-ink-2">
        Atlas needs {needed(wait)} on {wait.device_name}.{" "}
        {asks
          ? "Allow each folder when your Mac asks"
          : `Allow it in System Settings, Privacy & Security${reopens ? ", then reopen Atlas" : ""}`}
        ; Atlas carries on once it&apos;s allowed.
      </p>
      {here && (
        <div className="flex flex-wrap gap-2">
          {asks ? (
            <Button size="sm" onClick={() => void window.atlas.mac.switchOn(wait.connector)}>
              Allow
            </Button>
          ) : (
            <Button size="sm" onClick={() => void window.atlas.mac.openSettings(wait.connector)}>
              Open settings
            </Button>
          )}
          {reopens && (
            <Button size="sm" variant="ghost" onClick={() => void window.atlas.mac.reopen()}>
              Reopen Atlas
            </Button>
          )}
        </div>
      )}
    </CardFrame>
  );
}
