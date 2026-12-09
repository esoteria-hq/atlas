// The first launch's takeover, Setting up Atlas on this Mac, in the main window's first chunk.
import type { PageFile } from "../window-pages";
import { SettingUpHere } from "./SettingUpHere";

export const pages = {
  settingUpHere: { loads: "first-chunk", view: SettingUpHere },
} satisfies PageFile;

declare module "../../lib/nav-places" {
  interface Places {
    settingUpHere: typeof pages.settingUpHere;
  }
}
