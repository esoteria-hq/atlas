// Retained image/video bytes, and a recording the rep sent, preview locally and are released when
// the view closes; a picture in an answer reads its bytes the same way, and a HEIC or TIFF the
// engine's drawing of it (`OpenFile.preparedPicture`). A picture shown here fits and, pressed,
// opens large in the picture viewer (PictureViewer.tsx).
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { type OpenFile, PREVIEW_READ } from "../../api/files";
import { useSources } from "../../api/sources";
import { PictureViewer } from "./PictureViewer";
import { viewedPicture } from "./viewed-pictures";

const GUESSED_TYPE: Partial<Record<OpenFile["kind"], string>> = {
  image: "image/png",
  audio: "audio/mpeg",
};

export function MediaPreview({ file }: { file: OpenFile }) {
  const type = file.mediaType ?? GUESSED_TYPE[file.kind] ?? "video/mp4";
  const sources = useSources();
  const { read, attach } = useLocalSource(file.id, type, file.preparedPicture);
  // A picture fits where it is shown until the rep presses it, which opens it large.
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
          pictures={[viewedPicture(sources, { ...file, mediaType: type })]}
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

/** Reads a retained file's bytes, or with `prepared` the engine's drawing of a picture the pane
 * can't draw from them (`filePicture`); `attach` puts them on the element it is given as a local
 * URL, released when that element goes. */
export function useLocalSource(id: string, mediaType: string, prepared = false) {
  const sources = useSources();
  const read = useQuery({
    queryKey: [prepared ? "file-picture" : "file-bytes", id],
    // The file's own bytes carry no media type of their own: they show as `mediaType`.
    queryFn: async (): Promise<{ bytes: Uint8Array; mediaType?: string }> =>
      prepared && sources.filePicture
        ? sources.filePicture(id)
        : { bytes: await sources.fileBytes(id) },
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
