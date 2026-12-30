// One leaf drawn as what it is: a page of its words, a slide, a screen of cells, a print, a
// picture, an app's window. It takes its size from the box it stands in, so the shelf and the quick
// look draw the same one. Decorative: the piece's name is beside it.
import type { PDFDocumentProxy } from "pdfjs-dist";
import { useState } from "react";
import type { ArtifactView } from "../../../../contract/generated";
import { useFilesApi } from "../../../api/published-files";
import { shownOf } from "../../../api/engine-reads";
import { Icon, type IconName } from "../../../components/icon";
import type { Light } from "../../../lib/lights";
import { cn } from "../../../lib/utils";
import { useLocalSource } from "../../files/MediaPreview";
import { usePicture } from "../../files/PictureViewer";
import { viewedPicture } from "../../files/viewed-pictures";
import { picturesOf, type Project } from "../sites/sites";
import { TextLines } from "../TextLines";
import { type Leaf, ROWS } from "./leaves";
import "./shelf.css";
import { type AppCover, coverOf, type DrawnLeaf, type Shape } from "./use-leaves";

const FILLS = "block size-full min-h-0 object-cover";

export function LeafArt({
  shape,
  light,
  leaf,
  first,
  icon,
  word,
  large = false,
  blank = false,
  onRatio,
}: {
  shape: Shape;
  /** The ink of its kind. */
  light: Light;
  leaf: DrawnLeaf;
  /** The piece's first leaf, which a deck sets as its title slide. */
  first: boolean;
  icon: IconName;
  /** What it is, where there is nothing of it to show. */
  word: string;
  /** In the quick look, where there is room for all of a sheet's columns. */
  large?: boolean;
  /** Nothing yet: a thing to ask for, in the outline of what it would be. */
  blank?: boolean;
  /** A picture's own proportions, once it is read. */
  onRatio?: ((ratio: number) => void) | undefined;
}) {
  return (
    <span
      aria-hidden="true"
      data-leaf={leaf.as}
      data-shape={shape}
      data-light={light}
      data-first={(first && !blank) || undefined}
      data-blank={blank || undefined}
      className="leaf-art"
    >
      {shape === "window" && (
        <Bar host={leaf.as === "cover" || leaf.as === "shot" ? leaf.app.host : null} />
      )}
      {leaf.as === "words" ? (
        <Words lines={leaf.lines} />
      ) : leaf.as === "cells" ? (
        <Cells
          head={leaf.head}
          rows={leaf.rows}
          most={large ? leaf.head.length : SHELF_COLUMNS}
          padded={!large}
        />
      ) : leaf.as === "picture" ? (
        <Picture file={leaf.file} icon={icon} word={word} onRatio={onRatio} />
      ) : leaf.as === "still" ? (
        <img alt="" src={leaf.src} className={FILLS} />
      ) : leaf.as === "shot" ? (
        <Shot leaf={leaf} />
      ) : leaf.as === "cover" ? (
        <AppName app={leaf.app} />
      ) : leaf.as === "print" ? (
        <Print leaf={leaf} icon={icon} word={word} onRatio={onRatio} />
      ) : leaf.as === "waiting" ? (
        <span data-leaf-waiting="" className="piece-words text-ink-3">
          <TextLines headed lines={[0.62, 0.94, 1, 0.86, 0.97, 0.9, 0.54]} />
        </span>
      ) : (
        <Bare icon={icon} word={word} />
      )}
      {leaf.as === "still" && shape === "film" && (
        <span className="leaf-play">
          <Icon name="play" size="m" solid />
        </span>
      )}
    </span>
  );
}

function Bare({ icon, word }: { icon: IconName; word: string }) {
  return (
    <span data-piece-bare="" className="piece-bare">
      <Icon name={icon} size="xl" solid />
      <span>{word}</span>
    </span>
  );
}

function Words({ lines }: { lines: Extract<Leaf, { as: "words" }>["lines"] }) {
  return (
    <span data-only={lines.length === 1 || undefined} className="piece-words">
      {lines.map((line, i) => (
        <span key={i} data-line={line.as}>
          {line.words}
        </span>
      ))}
    </span>
  );
}

const NOTHING: readonly string[] = [];
const FIGURE = /^[-+(]?[$€£]?\s?[\d.,]+[%)]?$/;

/** As many as a sheet on the shelf can show with their figures whole. */
const SHELF_COLUMNS = 4;

function Cells({
  head,
  rows,
  most,
  padded,
}: Omit<Extract<Leaf, { as: "cells" }>, "as"> & {
  most: number;
  /** On the shelf a short sheet goes on in empty rows, as a sheet does. */
  padded: boolean;
}) {
  const columns = Math.max(2, Math.min(most, head.length));
  const empty = padded ? ROWS - rows.length : 0;
  const lines = [head, ...rows, ...Array.from({ length: empty }, () => NOTHING)];
  return (
    <span
      className="leaf-cells"
      data-columns={columns}
      style={{ gridTemplateColumns: `minmax(0, 1.3fr) repeat(${columns - 1}, minmax(0, 1fr))` }}
    >
      {lines.map((row, r) =>
        Array.from({ length: columns }, (_, c) => {
          const words = row[c] ?? "";
          return (
            <span
              key={`${r}:${c}`}
              data-column={c}
              data-head={r === 0 || undefined}
              data-figure={FIGURE.test(r > 0 ? words : (rows[0]?.[c] ?? "")) || undefined}
            >
              <span className="truncate">{words}</span>
            </span>
          );
        }),
      )}
    </span>
  );
}

function Picture({
  file,
  icon,
  word,
  onRatio,
}: {
  file: ArtifactView;
  icon: IconName;
  word: string;
  onRatio?: ((ratio: number) => void) | undefined;
}) {
  const files = useFilesApi();
  const { attach, bytes, failed } = usePicture(
    viewedPicture(files, { id: file.id, name: file.name, mediaType: file.media_type }),
  );
  const [broken, setBroken] = useState(false);
  if (failed || broken) return <Bare icon={icon} word={word} />;
  if (!bytes) return <span data-leaf-waiting="" className={cn(FILLS, "bg-paper-3")} />;
  return (
    <img
      ref={attach}
      alt=""
      data-piece-picture=""
      className={FILLS}
      onError={() => setBroken(true)}
      onLoad={({ currentTarget: { naturalWidth, naturalHeight } }) => {
        if (naturalWidth && naturalHeight) onRatio?.(naturalWidth / naturalHeight);
      }}
    />
  );
}

/** An app in its window, as its shelf stands it: its newest screen, else its name. */
export function SiteWindow({ project }: { project: Project }) {
  const [shot] = picturesOf(project);
  const app = coverOf(project);
  return (
    <LeafArt
      shape="window"
      light="dusk"
      leaf={shot ? { as: "shot", artifact: shot, app } : { as: "cover", app }}
      first
      icon="browser"
      word={app.name}
    />
  );
}

/** An app's window: its bar, with where its code is. */
function Bar({ host }: { host: string | null }) {
  return (
    <span className="piece-bar">
      <i />
      <i />
      <i />
      {host && <span>{host}</span>}
    </span>
  );
}

/** An app's own name, large, breaking after its owner's. */
function AppName({ app: { name, last } }: { app: AppCover }) {
  const [owner, ...rest] = name.split("/");
  return (
    <span data-app-cover="" className="app-cover">
      <b>
        {rest.length > 0 ? (
          <>
            {owner}/<wbr />
            {rest.join("/")}
          </>
        ) : (
          name
        )}
      </b>
      {last && <span>{last}</span>}
    </span>
  );
}

/** A screen of an app; bytes that never come, or aren't a picture, give way to its name. */
function Shot({ leaf }: { leaf: Extract<DrawnLeaf, { as: "shot" }> }) {
  const { artifact } = leaf;
  const { read, attach } = useLocalSource(
    artifact.file_id ?? "",
    shownOf(artifact.name)?.mediaType ?? "image/png",
  );
  const [broken, setBroken] = useState(false);
  if (read.isError || broken) return <AppName app={leaf.app} />;
  return (
    <img
      ref={attach}
      alt=""
      data-site-picture=""
      className={cn(FILLS, "object-top")}
      onError={() => setBroken(true)}
    />
  );
}

function Print({
  leaf,
  icon,
  word,
  onRatio,
}: {
  leaf: Extract<DrawnLeaf, { as: "print" }>;
  icon: IconName;
  word: string;
  onRatio?: ((ratio: number) => void) | undefined;
}) {
  const [failed, setFailed] = useState(false);
  const { pdf, number } = leaf;
  const paint = (canvas: HTMLCanvasElement | null) =>
    canvas
      ? paintOn(canvas, pdf, number, {
          painted: (ratio) => onRatio?.(ratio),
          failed: () => setFailed(true),
        })
      : undefined;
  if (failed) return <Bare icon={icon} word={word} />;
  return <canvas ref={paint} data-print={number} className={cn(FILLS, "bg-paper-2 object-top")} />;
}

/** The page painted on `canvas` once pdf.js is here; returns what stops it. */
function paintOn(
  canvas: HTMLCanvasElement,
  pdf: PDFDocumentProxy,
  number: number,
  on: { painted: (ratio: number) => void; failed: () => void },
): () => void {
  let live = true;
  let stop: () => void = () => undefined;
  void import("../../files/pdf-doc").then(({ paintPage }) => {
    if (live) stop = paintPage(pdf, number, canvas.clientWidth || 320, canvas, on);
  });
  return () => {
    live = false;
    stop();
  };
}
