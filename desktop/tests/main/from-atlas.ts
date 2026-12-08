// An IPC event as Electron gives main one from Atlas's own page (main/answer.ts answers no other):
// sent by the top frame of a window showing the packaged index.html.
import { join } from "node:path";
import { pathToFileURL } from "node:url";

/** The top frame of a window showing Atlas's packaged page. */
export const APP_FRAME = {
  url: pathToFileURL(join(__dirname, "../../src/renderer/index.html")).href,
  parent: null,
};

/** An event from Atlas's page in `sender`'s top frame, at `hash` when given (the capsule's). */
export function fromAtlas<S>(sender?: S, hash?: string) {
  return {
    sender,
    senderFrame: { ...APP_FRAME, url: hash ? `${APP_FRAME.url}#${hash}` : APP_FRAME.url },
  };
}
