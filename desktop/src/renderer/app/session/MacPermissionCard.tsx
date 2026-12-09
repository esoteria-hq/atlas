// The "Waiting for permission on <Mac>" card under a Mac tool's step that macOS keeps out.
import { useThisDevice } from "../../lib/this-device";
import type { MacPermissionWait } from "../../../contract/generated";
import {
  CardFoot,
  CardFrame,
  CardHead,
  CardHeading,
  CardMainKey,
} from "../../components/card-frame";
import { Button } from "../../components/ui/button";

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
        <CardFoot>
          {reopens && (
            <Button size="sm" variant="ghost" onClick={() => void window.atlas.mac.reopen()}>
              Reopen Atlas
            </Button>
          )}
          {asks ? (
            <CardMainKey onClick={() => void window.atlas.mac.switchOn(wait.connector)}>
              Allow
            </CardMainKey>
          ) : (
            <CardMainKey onClick={() => void window.atlas.mac.openSettings(wait.connector)}>
              Open settings
            </CardMainKey>
          )}
        </CardFoot>
      )}
    </CardFrame>
  );
}
