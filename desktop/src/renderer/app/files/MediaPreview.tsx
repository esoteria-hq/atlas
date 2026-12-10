// Retained image, video and audio bytes, previewed locally and released when the view closes.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { type OpenFile, PREVIEW_READ } from "../../api/files";
import { useFilesApi } from "../../api/published-files";
import { PictureViewer } from "./PictureViewer";
import { viewedPicture } from "./viewed-pictures";

const GUESSED_TYPE: Partial<Record<OpenFile["kind"], string>> = {
  image: "image/png",
  audio: "audio/mpeg",
};

export function MediaPreview({ file }: { file: OpenFile }) {
  const type = file.meta.mediaType ?? GUESSED_TYPE[file.kind] ?? "video/mp4";
  const filesApi = useFilesApi();
  const { read, attach } = useLocalSource(file.id, type, file.meta.preview?.preparedPicture);
  const [viewing, setViewing] = useState(false);
  if (read.isError) return <p role="alert">Preview unavailable. Download the original file.</p>;
  if (!read.data) return <p role="status">Opening the preview</p>;
  if (file.kind === "audio")
    return <audio ref={attach} aria-label={`Play ${file.name}`} controls className="w-full" />;
  return file.kind === "image" ? (
    <div className="flex min-w-0 justify-center">
      <button
        data-raw="tile"
        type="button"
        aria-label={`Open ${file.name}`}
        onClick={() => setViewing(true)}
        className="max-w-full flex-none cursor-zoom-in overflow-hidden rounded-[6px] bg-paper-2 shadow-lift"
      >
        <img
          ref={attach}
          alt={file.name}
          className="block max-h-[70vh] max-w-full object-contain"
        />
      </button>
      {viewing && (
        <PictureViewer
          pictures={[viewedPicture(filesApi, { ...file, mediaType: type })]}
          at={0}
          onClose={() => setViewing(false)}
        />
      )}
    </div>
  ) : (
    <video
      ref={attach}
      aria-label={file.name}
      controls
      preload="metadata"
      className="max-h-[70vh] max-w-full"
    />
  );
}

/** A retained file's bytes; `attach` puts them on an element as a local URL, freed when it goes. */
export function useLocalSource(id: string, mediaType: string, prepared = false) {
  const filesApi = useFilesApi();
  const read = useQuery({
    queryKey: [prepared ? "file-picture" : "file-bytes", id],
    queryFn: async (): Promise<{ bytes: Uint8Array; mediaType?: string }> =>
      prepared && filesApi.filePicture
        ? filesApi.filePicture(id)
        : { bytes: await filesApi.fileBytes(id) },
    ...PREVIEW_READ,
  });
  const drawn = read.data;
  const attach = (shown: HTMLImageElement | HTMLMediaElement | null) => {
    if (!shown || !drawn) return;
    const local = new Blob([new Uint8Array(drawn.bytes)], { type: drawn.mediaType ?? mediaType });
    const objectUrl = URL.createObjectURL(local);
    shown.src = objectUrl;
    return () => {
      shown.removeAttribute("src");
      URL.revokeObjectURL(objectUrl);
    };
  };
  return { read, attach };
}
