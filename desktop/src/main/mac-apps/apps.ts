// Apps on this computer (`apps.*`), each ask one of the Helper's app-* commands
// (docs/adr/2026-10-30-atlas-drives-apps-on-the-users-computer-through-the-helper.md).
import type { DeviceMethods, DeviceRefusalCode } from "../../contract/generated";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import type { HelperRequest } from "../helper/client";
import type { HelperReply } from "../helper/protocol";
import {
  BadReply,
  readActed,
  readFocus,
  readList,
  readPermissions,
  readResolved,
  readScreenshot,
  readState,
} from "./replies";

export type AppsMethod = Extract<keyof DeviceMethods, `apps.${string}`>;

export interface AppsHelper {
  request(request: HelperRequest): Promise<HelperReply>;
}

const COMMANDS: Record<AppsMethod, string> = {
  "apps.list": "app-list",
  "apps.resolve": "app-resolve",
  "apps.permissions": "permissions",
  "apps.state": "app-state",
  "apps.screenshot": "app-screenshot",
  "apps.click": "app-click",
  "apps.drag": "app-drag",
  "apps.move": "app-move",
  "apps.scroll": "app-scroll",
  "apps.key": "app-key",
  "apps.type": "app-type",
  "apps.set_value": "app-set-value",
  "apps.action": "app-action",
  "apps.focus": "app-focus",
  "apps.wait": "app-wait",
};

const SETTINGS = "System Settings, Privacy & Security";
const REFUSALS: Record<string, [DeviceRefusalCode, string]> = {
  accessibility_denied: [
    "accessibility_denied",
    `This computer doesn't let Atlas use its apps yet: in ${SETTINGS}, turn on Atlas under Accessibility.`,
  ],
  screen_recording_denied: [
    "screen_recording_denied",
    `This computer doesn't let Atlas see its apps' windows yet: in ${SETTINGS}, turn on Atlas under Screen Recording, then reopen Atlas.`,
  ],
  bad_request: ["bad_request", "The app couldn't take that request as it was given."],
  unknown_key: ["bad_request", "That isn't a key Atlas can press."],
  app_not_found: ["not_found", "No app by that name is on this computer."],
  app_changed: ["changed", "That process is now a different app. Find the app again by name."],
  app_not_running: ["not_found", "That app isn't running now: find it again by its name."],
  launch_failed: ["failed", "The app didn't open."],
  no_window: [
    "not_found",
    "The app has no open window here. Call FocusComputerApp to reopen or bring its window forward.",
  ],
  window_minimized: [
    "not_found",
    "The app's windows are minimized. Call FocusComputerApp to restore one.",
  ],
  window_on_other_space: [
    "not_found",
    "The app's window is on another desktop (for example, while Atlas is in full-screen). Call FocusComputerApp to bring it into view.",
  ],
  window_not_found: ["not_found", "That window isn't one of the app's windows on the screen now."],
  snapshot_expired: [
    "changed",
    "The app's elements were read again since that snapshot: read its state again for fresh ids.",
  ],
  element_not_found: ["not_found", "No element has that id in that snapshot."],
  element_offscreen: ["bad_request", "That element is outside the window: scroll to it first."],
  outside_window: ["bad_request", "That point is outside the app's window."],
  no_focused_field: ["not_found", "No field is selected in the app: click one first."],
  secure_field: ["off_limits", "That's a password field: the user types it themselves."],
  not_insertable: ["failed", "The field didn't take the words."],
  not_confirmed: [
    "failed",
    "The app reads back something other than what was asked: look before trying again.",
  ],
  press_unconfirmed: [
    "unconfirmed",
    "The app may have taken that press, but didn't say so: look before trying again.",
  ],
  not_settable: ["bad_request", "That element's value can't be set."],
  action_unsupported: ["bad_request", "That element doesn't have that action."],
  action_failed: ["failed", "The app didn't do that action."],
  input_failed: ["failed", "The input couldn't be sent to the app."],
  capture_failed: ["failed", "The window's picture couldn't be taken."],
  elevated_window: [
    "off_limits",
    "That app runs as administrator, so Windows keeps Atlas out of it: the user can open it again without administrator rights, or do this part themselves.",
  ],
  modifiers_unsupported: [
    "bad_request",
    "Windows can't send Ctrl, Shift or the Windows key to an app in the background: use the app's menu or button for it instead.",
  ],
  display_unavailable: [
    "failed",
    "No X11 display is reachable on this computer (DISPLAY is unset or unavailable): open Atlas inside a graphical X11 session and try again.",
  ],
  wayland_unsupported: [
    "off_limits",
    "Atlas can't drive apps in a pure Wayland session without X11/XWayland yet: switch to an X11 session or enable XWayland and try again.",
  ],
  atspi_unavailable: [
    "accessibility_denied",
    "Desktop accessibility (AT-SPI2) isn't running on this computer: turn on desktop accessibility in your desktop settings and reopen the app.",
  ],
  automation_failed: [
    "unconfirmed",
    "The app didn't answer Atlas in time: it may or may not have done it, so look before trying again.",
  ],
  app_not_responding: [
    "failed",
    "The app isn't answering, so nothing was done: wait a moment and look again, or tell the user it's stuck.",
  ],
  unknown_command: ["failed", "Atlas on this computer can't drive apps yet."],
  helper_missing: ["failed", "Atlas's helper isn't running on this computer, so nothing was done."],
  helper_exited: [
    "unconfirmed",
    "Atlas's helper on this computer stopped before it answered: it may or may not have done it, so look before trying again.",
  ],
  helper_timeout: [
    "unconfirmed",
    "Atlas's helper on this computer didn't answer in time: it may or may not have done it, so look before trying again.",
  ],
};

const ATLAS_ITSELF: [DeviceRefusalCode, string] = [
  "off_limits",
  "That's Atlas itself: it never drives its own window.",
];

/** Each ask as its Helper command; Atlas's own app (`process.pid`) is never listed, found or
 * driven, so nothing driving apps can read or press Atlas's own cards. */
export function macApps(helper: AppsHelper): Pick<DeviceHandlers, AppsMethod> {
  const ask =
    <M extends AppsMethod>(
      method: M,
      read: (
        reply: Record<string, unknown>,
        params: DeviceMethods[M]["params"],
      ) => DeviceMethods[M]["result"],
    ) =>
    async (params: DeviceMethods[M]["params"]): Promise<DeviceMethods[M]["result"]> => {
      if ("pid" in params && params.pid === process.pid) throw new DeviceRefused(...ATLAS_ITSELF);
      // An older helper ignores unknown fields. Give it a command it must refuse.
      const cmd =
        method === "apps.scroll" && "front_only" in params && params.front_only === true
          ? "app-scroll-front"
          : COMMANDS[method];
      const reply = await helper.request({ cmd, ...fields(params) });
      if (!reply.ok) throw refusal(reply.error);
      try {
        return read(reply, params);
      } catch (error) {
        if (!(error instanceof BadReply)) throw error;
        throw new DeviceRefused("failed", "Atlas's helper answered in a shape it doesn't know.");
      }
    };
  return {
    "apps.list": ask("apps.list", (reply) => {
      const listed = readList(reply);
      return { apps: listed.apps.filter((app) => app.pid !== process.pid) };
    }),
    "apps.resolve": ask("apps.resolve", (reply) => {
      const resolved = readResolved(reply);
      if (resolved.app.pid === process.pid) throw new DeviceRefused(...ATLAS_ITSELF);
      return resolved;
    }),
    "apps.permissions": ask("apps.permissions", readPermissions),
    "apps.state": ask("apps.state", (reply, params) =>
      readState(reply, params.front_only === true && params.check_scroll_support === true),
    ),
    "apps.screenshot": ask("apps.screenshot", readScreenshot),
    "apps.click": ask("apps.click", readActed),
    "apps.drag": ask("apps.drag", readActed),
    "apps.move": ask("apps.move", readActed),
    "apps.scroll": ask("apps.scroll", readActed),
    "apps.key": ask("apps.key", readActed),
    "apps.type": ask("apps.type", readActed),
    "apps.set_value": ask("apps.set_value", readActed),
    "apps.action": ask("apps.action", readActed),
    "apps.focus": ask("apps.focus", readFocus),
    "apps.wait": ask("apps.wait", () => ({})),
  };
}

/** Whether this computer lets Atlas drive and see apps: Accessibility and Screen Recording both. */
export async function appsAccess(helper: AppsHelper): Promise<"allowed" | "needs_permission"> {
  const reply = await helper.request({ cmd: "permissions" });
  return reply.ok && reply["accessibility"] === true && reply["screen_recording"] === true
    ? "allowed"
    : "needs_permission";
}

function fields(params: object): Record<string, unknown> {
  const given = Object.entries(params).filter(([, value]) => value !== null && value !== undefined);
  return Object.fromEntries(
    given.map(([name, value]) => [name === "start" ? "from" : name === "end" ? "to" : name, value]),
  );
}

function refusal(error: string): DeviceRefused {
  const [code, words] = REFUSALS[error] ?? ["failed", `The app couldn't do that (${error}).`];
  return new DeviceRefused(code, words);
}
