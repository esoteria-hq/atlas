import type { DocumentPickerAsset } from "expo-document-picker";
import type { ImagePickerAsset } from "expo-image-picker";
import { MESSAGE_FILES } from "../../../desktop/src/contract/generated";

const endings: Record<string, string> = MESSAGE_FILES.kinds.find(
  (kind) => kind.word === "Picture",
)!.endings;
function suffix(value: string) {
  return /\.[a-z0-9]+$/i.exec(value)?.[0].toLowerCase() ?? "";
}
export function photoFile(
  asset: ImagePickerAsset,
  number: number,
): DocumentPickerAsset {
  const original =
    (asset.fileName ?? asset.file?.name ?? "").split(/[\\/]/).pop()?.trim() ||
    "Photo " + number;
  const type =
    asset.mimeType ||
    asset.file?.type ||
    endings[suffix(asset.uri)] ||
    endings[suffix(original)];
  const ending = Object.keys(endings).find((ext) => endings[ext] === type);
  const name =
    ending && endings[suffix(original)] !== type
      ? original.replace(/\.[a-z0-9]+$/i, "") + ending
      : original;
  return {
    uri: asset.uri,
    name,
    mimeType: type,
    size: asset.file?.size ?? asset.fileSize,
    lastModified: asset.file?.lastModified ?? Date.now(),
    file: asset.file,
  };
}
export function remainingPhotos(count: number) {
  const left = MESSAGE_FILES.perMessage - count;
  if (left <= 0) throw new Error("Remove an attachment to add another.");
  return left;
}
