// Which links leave Atlas for the rep's browser or mail app: web and mail links, never anything
// else. A page loaded in an Atlas window would get `window.atlas`, so no window ever opens one.
import { isDriveFileLink } from "../shared/drive-file-links";
import { linksEdge } from "../preload/edges/links";
import { answer } from "./answer";

/** A web or mail link, safe to hand to the system. */
export const isOutsideLink = (url: string): boolean => /^(https?|mailto):/i.test(url);

/** window.atlas.links (preload/edges/links.ts): only a link of its kind reaches `open`, the user's
 * browser or mail app. */
export function answerLinks(open: (url: string) => Promise<void>): void {
  answer(linksEdge, {
    open: (_event, url: string) => {
      if (isOutsideLink(url)) void open(url);
    },
    openDriveFile: (_event, link: string) => {
      if (isDriveFileLink(link)) void open(link);
    },
  });
}
