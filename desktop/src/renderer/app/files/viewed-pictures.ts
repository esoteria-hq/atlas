// Which files open in the picture viewer (PictureViewer.tsx) rather than the side pane, and how
// the viewer reads one by the id the sources know it by (a published file's, a sent file's, a
// card file's): a picture the app draws reads its own bytes; a HEIC, HEIF or TIFF reads the
// engine's drawing of it, and Download still saves the file itself.
import { shownOf } from "../../api/engine-reads";
import type { AtlasSources } from "../../api/sources";
import type { ViewedPicture } from "./PictureViewer";

/** A file named `name` is a picture: one the app draws, or one the engine draws for it. */
export const isPictureNamed = (name: string): boolean => shownOf(name)?.kind === "image";

/** The picture `file` is, as the viewer reads it through `sources`. */
export function viewedPicture(
  sources: Pick<AtlasSources, "fileBytes" | "filePicture">,
  file: { id: string; name: string; mediaType?: string },
): ViewedPicture {
  const shown = shownOf(file.name);
  const ownBytes = () => sources.fileBytes(file.id);
  const { filePicture } = sources;
  const picture = {
    key: `file:${file.id}`,
    name: file.name,
    mediaType: file.mediaType ?? shown?.mediaType ?? "image/png",
  };
  return shown?.preparedPicture && filePicture
    ? { ...picture, read: () => filePicture(file.id), original: ownBytes }
    : { ...picture, read: ownBytes };
}
