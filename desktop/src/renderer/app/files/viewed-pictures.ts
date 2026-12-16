// Which files open in the picture viewer rather than the side pane, and how the viewer reads one.
import { shownOf } from "../../api/engine-reads";
import type { FilesApi } from "../../api/files";
import { isHeicFile } from "../../lib/extras-words";
import type { ViewedPicture } from "./PictureViewer";

export const isPictureNamed = (name: string): boolean =>
  shownOf(name)?.kind === "image" || isHeicFile({ name, type: "" });

export function viewedPicture(
  sources: Pick<FilesApi, "fileBytes" | "filePicture">,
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
  const prepared =
    Boolean(shown?.preparedPicture) || isHeicFile({ name: file.name, type: file.mediaType ?? "" });
  return prepared && filePicture
    ? { ...picture, read: () => filePicture(file.id), original: ownBytes }
    : { ...picture, read: ownBytes };
}
