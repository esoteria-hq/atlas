import { fromByteArray } from "base64-js";
import { Platform } from "react-native";
import { File, Directory, Paths, FileMode } from "expo-file-system";
import { shareAsync } from "expo-sharing";
import { randomUUID } from "expo-crypto";
import type { ArtifactView } from "../../desktop/src/contract/generated";
import type { EngineClient } from "./engine";
import { safeName, readFileParts } from "./library";

export async function picture(engine: EngineClient, file: ArtifactView) {
  const chunks: Uint8Array[] = [];
  let size = 0;
  await readFileParts(
    (offset) => engine.request("artifact.read", { id: file.id, offset }),
    (piece) => {
      size += piece.length;
      if (size > 12 * 1024 * 1024)
        throw new Error(
          "Save this image to Files to view it at full resolution.",
        );
      chunks.push(piece);
    },
  );
  const bytes = new Uint8Array(size);
  let at = 0;
  for (const chunk of chunks) {
    bytes.set(chunk, at);
    at += chunk.length;
  }
  return "data:" + file.media_type + ";base64," + fromByteArray(bytes);
}
export async function exportFile(engine: EngineClient, file: ArtifactView) {
  const read = (offset: number) =>
    engine.request("artifact.read", { id: file.id, offset });
  if (Platform.OS === "web") {
    const chunks: BlobPart[] = [];
    const name = await readFileParts(read, (part) =>
      chunks.push(part.slice().buffer),
    );
    const a = document.createElement("a");
    a.download = safeName(name || file.name);
    a.href = URL.createObjectURL(
      new Blob(chunks, { type: "application/octet-stream" }),
    );
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    return;
  }
  const directory = new Directory(Paths.cache, randomUUID());
  directory.create();
  try {
    const output = new File(directory, safeName(file.name));
    output.create();
    const handle = output.open(FileMode.WriteOnly);
    let name;
    try {
      name = await readFileParts(read, (data) => handle.writeBytesSync(data));
    } finally {
      handle.close();
    }
    if (name && safeName(name) !== output.name)
      await output.move(new File(directory, safeName(name)));
    await shareAsync(output.uri);
  } finally {
    directory.delete();
  }
}

export async function shareJson(
  name: "atlas-vault-backup.json" | "Atlas.json",
  text: string,
) {
  const type = "application/json";
  if (Platform.OS === "web") {
    const link = document.createElement("a");
    link.download = name;
    link.href = URL.createObjectURL(new Blob([text], { type }));
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    return;
  }
  const temp = new Directory(Paths.cache, randomUUID());
  temp.create();
  try {
    const file = new File(temp, name);
    file.create();
    await file.write(text);
    await shareAsync(file.uri, { mimeType: type, UTI: "public.json" });
  } finally {
    temp.delete();
  }
}
