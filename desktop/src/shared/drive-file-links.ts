// Which links Open in {app} opens: a Drive file's web link on its provider's own host (Google's,
// or the rep's OneDrive or SharePoint), never another site's
// (docs/adr/2026-10-21-office-files-live-in-the-reps-drive.md). Main checks it before the rep's
// browser opens one, and the website's bridge does the same.

const DRIVE_FILE_HOSTS = new Set([
  "docs.google.com",
  "drive.google.com",
  // A personal OneDrive's webUrl, and its short links.
  "onedrive.live.com",
  "1drv.ms",
]);
// A work or school OneDrive (contoso-my.sharepoint.com) or SharePoint site (contoso.sharepoint.com).
const SHAREPOINT = /^[a-z0-9-]+\.sharepoint\.com$/;

/** A Drive file's web link: https, on its provider's own host, with no sign-in or port in it. */
export function isDriveFileLink(url: string): boolean {
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return false;
  }
  return (
    parsed.protocol === "https:" &&
    (DRIVE_FILE_HOSTS.has(parsed.hostname) || SHAREPOINT.test(parsed.hostname)) &&
    !parsed.username &&
    !parsed.password &&
    !parsed.port
  );
}
