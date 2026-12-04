// The first launch's takeover where Atlas can run on this computer: Setting up Atlas on this Mac,
// in the main window's first chunk (app/window-pages.ts), as Welcome is.
import type { PageFile } from "../window-pages";
import { SettingUpHere } from "./SettingUpHere";

export const pages = {
  settingUpHere: { loads: "first-chunk", view: SettingUpHere },
} satisfies PageFile;

declare module "../shell/nav" {
  interface Places {
    settingUpHere: typeof pages.settingUpHere;
  }
}
