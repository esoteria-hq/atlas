// The native menu bar and system tray: Atlas's status, voice, meetings, pages, updates, Save a debug
// report… off a Mac, and Quit.
import { systemAccelerator, defaultKeys } from "../shared/keys";
import { HEALTHY, type KeysHealth, dictateKeyWord } from "../shared/key-health";
import { app, Menu, type MenuItemConstructorOptions, nativeImage, Tray } from "electron";
import { join } from "node:path";
import type { MeetingCaptureState } from "../contract/generated";
import type { MainWindowPage, UpdateState } from "../preload/bridge";
import type { SocketConnectionState } from "../shared/engine-client";
import { REACH_WORDS, type Reach } from "../shared/reach";
import { readyToInstall } from "../shared/update-phase";
import { quietWhileOpen } from "./menu-quiet";
import { type KeyChoices } from "../shared/keys";

export type TrayPage = MainWindowPage;
export interface TrayState {
  onboarded: boolean;
  keysReady: boolean;
  micAllowed: boolean;
  /** Compose's socket: voice starts only while it is open. */
  connection: SocketConnectionState;
  /** How far Atlas is out of reach: main's one state, which the window's banner reads too
   * (`shared/reach.ts`). */
  reach: Reach;
  dictate: "idle" | "listening" | "working";
  compose:
    | "idle"
    | "listening"
    | "finishing"
    | "working"
    | "answer"
    | "questions"
    | "picking"
    | "point-ask";
  /** The keys chosen on this computer; the defaults when absent. */
  keys?: KeyChoices;
  /** Whether the keys work, and the backup Dictate is on; healthy when absent. */
  keysHealth?: KeysHealth;
  meeting: MeetingCaptureState;
  update: UpdateState;
}
export interface TrayPorts {
  state(): TrayState;
  onChange(listener: () => void): () => void;
  open(page?: TrayPage): void;
  dictate(): void;
  compose(): void;
  pointAndChat?(): void;
  record(): Promise<void>;
  install(): Promise<string | null>;
  notice(text: string): void;
  /** What needs the user, a line each under the status (main/needs.ts); none when nothing does. */
  needs?(): MenuItemConstructorOptions[];
  /** Save a debug report… (main/debug-report.ts), offered here off a Mac, which has no Help menu
   * to offer it (app-menu.ts). */
  debugReport?(): void;
}

/** Read live state on every opening. Voice actions run after the native menu gives focus back. */
export function createTray(ports: TrayPorts): Tray {
  const mac = process.platform === "darwin";
  const icon = nativeImage.createFromPath(
    join(__dirname, "..", "..", "resources", mac ? "trayIcon.png" : "trayIconWin.png"),
  );
  const tray = new Tray(icon);
  // An icon that didn't load draws an empty item nobody can find: the name stands in for it.
  if (icon.isEmpty()) tray.setTitle("Atlas");
  tray.setToolTip("Atlas");
  // Linux's tray (StatusNotifierItem) reports no click and can't pop a menu up: it opens the menu
  // set on the icon, so that one is set again each time the state changes.
  const linux = process.platform === "linux";
  const refresh = () => {
    menu = quietWhileOpen(trayMenu(ports));
    if (linux) tray.setContextMenu(menu);
  };
  let menu = quietWhileOpen(trayMenu(ports));
  if (linux) tray.setContextMenu(menu);
  const popup = () => {
    refresh();
    tray.popUpContextMenu(menu);
  };
  const unsubscribe = ports.onChange(refresh);
  app.on("will-quit", unsubscribe);
  tray.on("click", mac ? popup : () => ports.open());
  tray.on("right-click", popup);
  return tray;
}

function trayMenu(ports: TrayPorts): Menu {
  const state = { ...ports.state() };
  return Menu.buildFromTemplate([
    { label: trayStatus(state), enabled: false },
    { type: "separator" },
    ...(ports.needs?.() ?? []),
    { label: "Open Atlas", click: () => ports.open() },
    ...voiceItems(ports, state),
    { type: "separator" },
    { label: "Connectors", click: () => ports.open("connectors") },
    { label: "Settings", click: () => ports.open("settings") },
    ...(process.platform !== "darwin" && ports.debugReport
      ? [{ label: "Save a debug report…", click: () => ports.debugReport?.() }]
      : []),
    { type: "separator" },
    ...(readyToInstall(state.update)
      ? [
          {
            label: "Restart to update",
            click: () => {
              void ports
                .install()
                .then((why) => {
                  if (why) ports.notice(why);
                })
                .catch(() =>
                  ports.notice("Atlas couldn't start the update. Try again in Settings."),
                );
            },
          },
        ]
      : []),
    { label: "Quit Atlas", click: () => app.quit() },
  ]);
}

/** Dictate, Compose and Record a meeting as the tray shows them, enabled as it enables them: the
 * app menu's Atlas menu and the Dock's menu show the same items (`app-menu.ts`). */
export function voiceItems(ports: TrayPorts, state: TrayState): MenuItemConstructorOptions[] {
  const ready = voiceReady(state);
  const keys = state.keys ?? defaultKeys(process.platform);
  const health = state.keysHealth ?? HEALTHY;
  const dictateChord =
    keys.dictate !== "fn"
      ? systemAccelerator({ chord: keys.dictate, platform: process.platform })
      : null;
  const dictateHeld = health.taken.includes("dictate");
  const composeChord = health.taken.includes("compose")
    ? null
    : systemAccelerator({ chord: keys.compose, platform: process.platform });
  return [
    {
      // A chord sits in the menu's key column like Compose's; fn and Right Ctrl aren't chords a
      // menu can show there, so they ride the words in brackets.
      label: `${state.dictate === "listening" ? "Stop dictation" : state.dictate === "working" ? "Finishing dictation…" : "Start dictation"}${dictateChord || dictateHeld ? "" : ` (${dictateKeyWord(keys, health, process.platform)})`}`,
      ...(dictateChord && { accelerator: dictateChord, registerAccelerator: false }),
      enabled:
        state.dictate === "listening" ||
        (ready && state.dictate === "idle" && state.compose !== "listening"),
      click: () => deferVoice(ports, "dictate", state.dictate),
    },
    {
      label:
        state.compose === "finishing"
          ? "Finishing Compose…"
          : ["listening", "working"].includes(state.compose)
            ? "Stop Compose"
            : "Compose",
      ...(composeChord ? { accelerator: composeChord } : {}),
      registerAccelerator: false,
      enabled:
        state.compose === "listening" ||
        state.compose === "working" ||
        (state.compose !== "finishing" && ready),
      click: () => deferVoice(ports, "compose", state.compose),
    },
    ...(ports.pointAndChat
      ? [
          {
            label: "Point and Chat…",
            enabled:
              state.onboarded &&
              state.connection === "open" &&
              !state.update.tooOld &&
              !updating(state) &&
              state.compose !== "working" &&
              state.compose !== "finishing" &&
              state.compose !== "picking",
            click: () => setTimeout(() => ports.pointAndChat?.(), 0),
          },
        ]
      : []),
    {
      label:
        state.meeting.state === "recording"
          ? "Stop recording"
          : state.meeting.state === "saving"
            ? "Saving recording…"
            : state.meeting.state === "starting"
              ? "Starting recording…"
              : "Record a meeting",
      enabled:
        state.meeting.state === "recording" ||
        (state.onboarded && state.micAllowed && state.meeting.state === "idle" && !updating(state)),
      click: () => {
        const now = ports.state();
        if (now.meeting.state !== state.meeting.state) return;
        if (
          now.meeting.state !== "recording" &&
          (!now.onboarded || !now.micAllowed || updating(now))
        )
          return;
        void ports
          .record()
          .catch((error) =>
            ports.notice(
              error instanceof Error
                ? error.message
                : "Atlas couldn't record this meeting. Try again.",
            ),
          );
      },
    },
  ];
}

export function trayStatus(state: TrayState): string {
  if (state.meeting.state === "recording") {
    const started = state.meeting.started_at;
    const seconds = started
      ? Math.max(0, Math.floor((Date.now() - Date.parse(started)) / 1000))
      : null;
    const clock =
      seconds === null
        ? ""
        : ` ${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
    return `Atlas · Recording${clock}`;
  }
  if (state.dictate === "listening" || state.compose === "listening") return "Atlas · Listening";
  if (state.dictate === "working" || ["working", "finishing"].includes(state.compose))
    return "Atlas · Working";
  if (state.meeting.state === "saving") return "Atlas · Saving recording…";
  if (state.meeting.state === "starting") return "Atlas · Starting recording…";
  if (!state.onboarded) return "Atlas · Finish setup";
  if (process.platform !== "linux" && !state.micAllowed) return "Atlas · Mic blocked";
  if (process.platform !== "linux" && !state.keysReady) return "Atlas · Keys unavailable";
  if (state.update.tooOld) return "Atlas · Update required";
  return `Atlas · ${REACH_WORDS[state.reach].tray}`;
}

function voiceReady(state: TrayState): boolean {
  return (
    state.onboarded &&
    state.keysReady &&
    state.micAllowed &&
    state.connection === "open" &&
    !state.update.tooOld &&
    !updating(state)
  );
}

function deferVoice(
  ports: TrayPorts,
  key: "dictate" | "compose",
  phase: TrayState["compose"],
): void {
  // Electron returns focus to the previous app after dispatching the native menu action.
  setTimeout(() => {
    const state = ports.state();
    const current = state[key];
    if (current !== phase || current === "finishing") return;
    if (current !== "listening" && current !== "working" && !voiceReady(state)) return;
    ports[key]();
  }, 0);
}

function updating(state: TrayState): boolean {
  return ["waiting", "verifying", "installing"].includes(state.update.phase ?? "idle");
}
