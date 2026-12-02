// The first launch's takeovers where Atlas can run on this computer: Where should Atlas work? and
// Setting up Atlas on this Mac, in the main window's first chunk (app/window-pages.ts), as Welcome is.
import type { PageFile } from "../window-pages";
import { SettingUpHere } from "./SettingUpHere";
import { WhereAtlasWorks } from "./WhereAtlasWorks";

export const pages = {
  whereAtlasWorks: { loads: "first-chunk", view: WhereAtlasWorks },
  settingUpHere: { loads: "first-chunk", view: SettingUpHere },
} satisfies PageFile;

declare module "../shell/nav" {
  interface Places {
    whereAtlasWorks: typeof pages.whereAtlasWorks;
    settingUpHere: typeof pages.settingUpHere;
  }
}
