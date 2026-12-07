// The computer as a coding job's places are read on it, on a Mac and on Linux alike: Linux's box
// is made from it (`linux-box.ts`), and a side copy's project walked with it (`side-copy.ts`).
import { readdirSync, realpathSync, statSync } from "node:fs";

export interface Look {
  /** Where a path really is and whether it is a folder; null when nothing is there. */
  found(path: string): { real: string; folder: boolean } | null;
  names(folder: string): string[];
}

export const realLook: Look = {
  found: (path) => {
    try {
      const real = realpathSync(path);
      return { real, folder: statSync(real).isDirectory() };
    } catch {
      return null;
    }
  },
  names: (folder) => {
    try {
      return readdirSync(folder);
    } catch {
      return [];
    }
  },
};
