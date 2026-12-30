// A published file as its cover: its picture, else what it says (`cover-words.ts`), read once it is
// near and kept. Used wherever a piece is shown: Make, the Library, an area's board, and an opened
// piece whose preview can't be drawn.
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useRef } from "react";
import type { ArtifactView } from "../../../contract/generated";
import type { FilesApi } from "../../api/files";
import { useFilesApi } from "../../api/published-files";
import { Icon } from "../../components/icon";
import { useNearView } from "../../lib/use-near-view";
import { cn } from "../../lib/utils";
import { usePicture } from "../files/PictureViewer";
import { viewedPicture } from "../files/viewed-pictures";
import { Cover } from "./Cover";
import { cellsOf, type Opening, openingOf } from "./cover-words";
import { KIND_MARK, type PieceKind } from "./kinds";
import { sheetQuery } from "./sheet-peek";

/** Past this a file is not read for its cover: lines of dots stand on it instead. */
const MOST_BYTES = 8_000_000;
const WORDS = /\.(docx?|pptx?|pdf|md|markdown|txt|csv|tsv|html?|json|odt|odp|rtf)$/i;

type Covered = Pick<ArtifactView, "id" | "name" | "media_type" | "size">;

const hasWords = (file: Covered, kind: PieceKind) =>
  (kind === "document" || kind === "deck" || kind === "other") &&
  WORDS.test(file.name) &&
  file.size <= MOST_BYTES;

const wordsQuery = (files: Pick<FilesApi, "fileText">, id: string) => ({
  queryKey: ["cover-words", id] as const,
  queryFn: async () => (await files.fileText(id)).text,
  staleTime: Infinity,
  retry: false,
});

const thumbnailOf = (file: object): string | null => {
  const raw: unknown = Reflect.get(file, "thumbnail");
  if (typeof raw !== "string" || !raw.trim()) return null;
  return /^(data:|https?:\/\/)/.test(raw) ? raw : `data:image/png;base64,${raw}`;
};

const FILLS = "absolute inset-0 block size-full bg-paper-3 object-cover";

export function FileCover({
  file,
  kind,
  title,
  named = false,
}: {
  file: Covered;
  kind: PieceKind;
  title: string;
  /** Its name stands on it until its words do: where none is under it. */
  named?: boolean;
}) {
  const name = named ? { head: title, lines: [] } : null;
  const thumbnail = thumbnailOf(file);
  if (thumbnail)
    return (
      <>
        <img alt="" data-tile-visual="" src={thumbnail} className={FILLS} />
        {(kind === "video" || kind === "audio") && (
          <span
            aria-hidden="true"
            data-media-badge={kind}
            className="absolute right-2 bottom-2 grid size-7 place-items-center rounded-full bg-paper-2 text-ink shadow-(--shadow-card)"
          >
            <Icon name={KIND_MARK[kind]} size="xs" solid />
          </span>
        )}
      </>
    );
  if (kind === "picture") return <PictureCover file={file} />;
  if (kind === "sheet") return <SheetCover file={file} />;
  if (hasWords(file, kind)) return <WordsCover file={file} kind={kind} title={title} name={name} />;
  return <Cover shape={kind} icon={KIND_MARK[kind]} opening={name} />;
}

function WordsCover({
  file,
  kind,
  title,
  name,
}: {
  file: Covered;
  kind: PieceKind;
  title: string;
  name: Opening | null;
}) {
  const files = useFilesApi();
  const box = useRef<HTMLSpanElement>(null);
  const near = useNearView(box);
  const text = useQuery({ ...wordsQuery(files, file.id), enabled: near }).data;
  return (
    <span ref={box} className="absolute inset-0 block">
      <Cover
        shape={kind}
        icon={KIND_MARK[kind]}
        opening={(text && openingOf(text, file.name, title)) || name}
        rows={text ? cellsOf(text, file.name) : null}
      />
    </span>
  );
}

function SheetCover({ file }: { file: Covered }) {
  const files = useFilesApi();
  const box = useRef<HTMLSpanElement>(null);
  const near = useNearView(box);
  const asText = cellsOf("a", file.name) !== null;
  const sheet = useQuery({ ...sheetQuery(files, file.id), enabled: near && !asText }).data;
  const text = useQuery({ ...wordsQuery(files, file.id), enabled: near && asText }).data;
  const rows = asText ? cellsOf(text ?? "", file.name) : sheet?.rows;
  return (
    <span ref={box} className="absolute inset-0 block">
      <Cover shape="sheet" icon={KIND_MARK.sheet} rows={rows ?? null} />
    </span>
  );
}

function PictureCover({ file }: { file: Covered }) {
  const filesApi = useFilesApi();
  const box = useRef<HTMLSpanElement>(null);
  const near = useNearView(box);
  const { attach, bytes, failed } = usePicture(
    near
      ? viewedPicture(filesApi, { id: file.id, name: file.name, mediaType: file.media_type })
      : null,
  );
  if (failed) return <Cover shape="picture" icon={KIND_MARK.picture} />;
  return (
    <span
      ref={box}
      data-picture-card=""
      data-tile-visual=""
      data-tile-waiting={bytes ? undefined : ""}
      className="absolute inset-0 block overflow-hidden bg-paper-3"
    >
      {bytes && (
        <img ref={attach} alt="" loading="lazy" data-piece-picture="" className={cn(FILLS)} />
      )}
      <span
        aria-hidden="true"
        data-picture-ring=""
        className="pointer-events-none absolute inset-0 rounded-[14px] shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
      />
    </span>
  );
}

/** A cover as large as a preview: drawn at its own size and enlarged whole, less in a short
 * window. */
export function LargeCover({ children }: { children: ReactNode }) {
  return (
    <span className="relative block aspect-[4/3] w-[240px] [zoom:2] [@media(max-height:720px)]:[zoom:1.25]">
      {children}
    </span>
  );
}
