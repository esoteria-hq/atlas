// Which links leave Atlas for the user's browser or mail app: web and mail links, never anything
// else, as a page loaded in an Atlas window would get `window.atlas`.
import { isDriveFileLink } from "../shared/drive-file-links";
import { linksEdge } from "../preload/edges/links";
import { answer } from "./answer";

export const isOutsideLink = (url: string): boolean => /^(https?|mailto):/i.test(url);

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
