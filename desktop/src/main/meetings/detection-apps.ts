// Known call applications and browser owners, ported from Old Atlas meeting-detect.ts.
export const CALL_APPS =
  /^(us\.zoom\.xos|zoom\.exe|com\.microsoft\.teams2?|ms-teams\.exe|teams\.exe|com\.tinyspeck\.slackmacgap|slack\.exe|com\.hnc\.Discord|discord\.exe|com\.webex\.meetingmanager|Cisco-Systems\.Spark|atmgr\.exe|webexhost\.exe|cisco webex meetings\.exe|webex\.exe|ciscocollabhost\.exe|com\.apple\.FaceTime|net\.whatsapp\.WhatsApp|desktop\.WhatsApp)$/i;
const BROWSERS = new Map([
  ["com.google.Chrome", "Google Chrome"],
  ["com.google.Chrome.beta", "Google Chrome Beta"],
  ["com.google.Chrome.dev", "Google Chrome Dev"],
  ["com.google.Chrome.canary", "Google Chrome Canary"],
  ["org.chromium.Chromium", "Chromium"],
  ["com.microsoft.edgemac", "Microsoft Edge"],
  ["com.microsoft.edgemac.Beta", "Microsoft Edge Beta"],
  ["com.microsoft.edgemac.Dev", "Microsoft Edge Dev"],
  ["com.microsoft.edgemac.Canary", "Microsoft Edge Canary"],
  ["company.thebrowser.Browser", "Arc"],
  ["company.thebrowser.dia", "Dia"],
  ["ai.perplexity.comet", "Comet"],
  ["com.brave.Browser", "Brave Browser"],
  ["com.brave.Browser.beta", "Brave Browser Beta"],
  ["com.brave.Browser.nightly", "Brave Browser Nightly"],
  ["com.apple.Safari", "Safari"],
  ["com.apple.WebKit.GPU", "Safari"],
  ["com.apple.WebKit.WebContent", "Safari"],
  ["com.vivaldi.Vivaldi", "Vivaldi"],
  ["com.operasoftware.Opera", "Opera"],
  ["com.operasoftware.OperaGX", "Opera GX"],
  ["org.mozilla.firefox", "Firefox"],
  ["org.mozilla.plugincontainer", "Firefox"],
  ["org.mozilla.firefoxdeveloperedition", "Firefox Developer Edition"],
  ["org.mozilla.nightly", "Firefox Nightly"],
  ["app.zen-browser.zen", "Zen"],
]);
/** The browsers, by bundle id, whose open tabs meeting detection reads by AppleScript, so each
 * needs Automation: every one above but WebKit's and Firefox's helper processes and the browsers
 * that answer no AppleScript (Firefox, Zen). */
export const TAB_READ_BROWSERS: readonly string[] = [...BROWSERS.keys()].filter(
  (bundleId) => !/^(com\.apple\.WebKit\.|org\.mozilla\.|app\.zen-browser\.)/.test(bundleId),
);

export function browserName(holder: string): string | null {
  const shim = [
    "com.google.Chrome.app.",
    "com.microsoft.edgemac.app.",
    "com.brave.Browser.app.",
  ].find((prefix) => holder.startsWith(prefix));
  return BROWSERS.get(shim ? shim.slice(0, -5) : holder) ?? null;
}
export function roomUrls(text: string): string[] {
  const urls = text.match(/https:\/\/[^\s,]+/g) ?? [];
  return urls
    .filter((url) =>
      /^https:\/\/(meet\.google\.com\/[a-z-]+|(?:[a-z0-9-]+\.)?zoom\.us\/(?:j|wc)\/|teams\.(?:microsoft|live)\.com\/|teams\.cloud\.microsoft\/|[a-z0-9-]+\.webex\.com\/(?:meet|wbxmjs|webappng|join)\/|whereby\.com\/[a-z0-9-]+|meet\.jit\.si\/\w|app\.slack\.com\/huddle\/|app\.chime\.aws\/meetings\/|(?:app|meet)\.goto\.com\/)/i.test(
        url,
      ),
    )
    .map((link) => {
      const url = new URL(link);
      url.search = "";
      url.hash = "";
      return url.toString().replace(/\/$/, "");
    });
}
export function titleRoom(text: string): string | null {
  const meet = /\bMeet\b[^\n]{0,8}\b([a-z]{3}-[a-z]{4}-[a-z]{3})\b/i.exec(text);
  if (meet) return `https://meet.google.com/${meet[1]}`;
  return (
    roomUrls(text)[0] ??
    (/\bZoom Meeting\b/.test(text)
      ? "zoom-web"
      : /\| Microsoft Teams\b/.test(text)
        ? "teams-web"
        : null)
  );
}

export function callTitle(signal: string): string {
  const app = callApp(signal);
  return app ? `${app} meeting` : "Unscheduled meeting";
}

/** The meeting app a call's signal or link names ("Google Meet", "Zoom"), or null. */
export function callApp(signal: string): string | null {
  return signal.includes("meet.google.com")
    ? "Google Meet"
    : /zoom/i.test(signal)
      ? "Zoom"
      : /teams/i.test(signal)
        ? "Microsoft Teams"
        : /slack/i.test(signal)
          ? "Slack"
          : /discord/i.test(signal)
            ? "Discord"
            : /webex|spark/i.test(signal)
              ? "Webex"
              : /facetime/i.test(signal)
                ? "FaceTime"
                : /whatsapp/i.test(signal)
                  ? "WhatsApp"
                  : null;
}
