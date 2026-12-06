// Which files open in the picture viewer rather than the side pane, and how the viewer reads one.
import { shownOf } from "../../api/engine-reads";
import type { AtlasSources } from "../../api/sources";
import type { ViewedPicture } from "./PictureViewer";

export const isPictureNamed = (name: string): boolean => shownOf(name)?.kind === "image";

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
