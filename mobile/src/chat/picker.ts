import { Platform } from "react-native";
import { getDocumentAsync } from "expo-document-picker";
import {
  launchCameraAsync,
  launchImageLibraryAsync,
  requestCameraPermissionsAsync,
} from "expo-image-picker";
import { photoFile, remainingPhotos } from "./attachments";

export type Source = "camera" | "photos" | "files";
export async function chooseFiles(source: Source, count: number) {
  const limit = remainingPhotos(count);
  if (source === "files") {
    const result = await getDocumentAsync({ multiple: true, base64: false });
    return result.assets ?? [];
  }
  if (
    source === "camera" &&
    Platform.OS === "ios" &&
    !(await requestCameraPermissionsAsync()).granted
  )
    throw new Error(
      "To take a photo, allow camera access in iPhone Settings. You can still choose an existing photo.",
    );
  const result =
    source === "camera"
      ? await launchCameraAsync({ mediaTypes: ["images"] })
      : await launchImageLibraryAsync({
          mediaTypes: ["images"],
          allowsMultipleSelection: limit > 1,
          selectionLimit: limit,
          orderedSelection: true,
        });
  return (result.assets ?? []).map((photo, index) =>
    photoFile(photo, count + index + 1),
  );
}
