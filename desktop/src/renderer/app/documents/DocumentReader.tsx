// A document open (old Atlas apps/desktop/src/renderer/views/atlas/DocumentsReader.tsx; old Atlas
// ADR-1858, ADR-1904, ADR-2008): its sections in its writer's words and order, an index beside
// them (the section in view in full ink, none when it all fits on one screen), Earlier and Later
// among documents of its kind, and a write-up's brief.
import { type RefObject, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import type {
  DocFile,
  DocumentStep,
  OpenDocument,
  ReaderSection,
  SourceRecord,
} from "../../api/documents";
import { useFile } from "../../api/files";
import { Icon, type IconName } from "../../components/icon";
import { Skeleton } from "../../components/page";
import { Markdown } from "../../components/markdown";
import { Button } from "../../components/ui/button";
import { weekdayDateOf } from "../../lib/time";
import { useNavigator } from "../../store/nav";
import { useLinks } from "../shell/links";
import { cn } from "../../lib/utils";
import { FileKeys } from "../files/FileKeys";
import { FileBody } from "../files/FileView";
import { PictureViewer } from "../files/PictureViewer";
import { isPictureNamed, viewedPicture } from "../files/viewed-pictures";
import { useSources } from "../../api/sources";
import { docIcon, headingOf, topLine } from "./documents-words";

/** A brief's sections, each with its one mark. */
const GLYPH: Record<string, IconName> = {
  lead: "target",
  first_move: "flag",
  needs_you: "yes",
  money: "trend",
  the_day: "cal",
  overnight: "moon",
  watching: "eye",
};

export function DocumentReader({
  open,
  onStep,
  onOpenDocument,
  onOpenFile,
  onOpenMeeting,
}: {
  open: OpenDocument;
  /** Earlier or Later among documents of its kind, in place of this one. */
  onStep: (id: string) => void;
  onOpenDocument: (id: string) => void;
  onOpenFile: (file: DocFile) => void;
  /** Its meeting's page, or its entry on the Calendar for a brief that was no meeting. */
  onOpenMeeting: (meetingId: string, notAMeeting: boolean) => void;
}) {
  const titleId = useId();
  const navigator = useNavigator();
  const { document: doc, sections, briefId } = open;
  const body = useRef<HTMLDivElement>(null);
  const lit = useSectionInView(body, sections);
  const day = weekdayDateOf(new Date(`${doc.forDate}T12:00:00`));
  const jump = (key: string) =>
    body.current?.querySelector(`[data-key="${key}"]`)?.scrollIntoView({
      behavior: window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
      block: "start",
    });
  return (
    // A reading page (R135): focus rests on what scrolls it, and the arrows scroll the text.
    <article aria-labelledby={titleId} data-reading="">
      <div className="mb-5 flex flex-col gap-1.5">
        <span className="flex items-center gap-1.5 text-faint text-ink-3">
          <Icon name={docIcon(doc)} size="s" />
          {topLine(doc)}
        </span>
        <h1 id={titleId} tabIndex={-1} className="m-0 font-display text-page outline-none">
          {headingOf(doc)}
        </h1>
        {doc.line && <p className="m-0 text-row leading-[1.55] text-ink-3">{doc.line}</p>}
        <div className="mt-1.5 flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1 text-meta text-ink-2">
            <Pager step={open.earlier} word="Earlier" icon="left" onStep={onStep} />
            <span className="tabular-nums">{day}</span>
            <Pager step={open.later} word="Later" icon="right" onStep={onStep} />
          </div>
          {doc.meetingId && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => onOpenMeeting(doc.meetingId ?? "", !!doc.notAMeeting)}
            >
              <Icon name="cal" size="xs" />
              {doc.notAMeeting ? "Open in Calendar" : "Open the meeting"}
            </Button>
          )}
          {doc.routine && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => navigator.go("routines", { id: doc.routine?.id ?? "" })}
            >
              <Icon name="repeat" size="xs" />
              Open the routine
            </Button>
          )}
          {doc.kind === "post" && briefId && (
            <Button variant="ghost" size="sm" onClick={() => onOpenDocument(briefId)}>
              <Icon name="doc" size="xs" />
              The brief before it
            </Button>
          )}
        </div>
      </div>
      {doc.file ? (
        <DocumentFile id={doc.file} fromRoutine={!!doc.routine} session={doc.session} />
      ) : sections.length === 0 ? (
        <p className="m-0 text-faint text-ink-3">Atlas filed this document with no words in it.</p>
      ) : (
        <div
          className={cn(
            "grid gap-8 max-[900px]:grid-cols-1",
            sections.length >= 4 ? "grid-cols-[max-content_minmax(0,1fr)]" : "grid-cols-1",
          )}
        >
          {/* A short document needs no contents: four sections or more get the list. */}
          <nav
            aria-label="Sections"
            className={cn(
              "sticky top-4 flex flex-col gap-0.5 self-start max-[900px]:hidden",
              sections.length < 4 && "hidden",
            )}
          >
            <span className="label mb-2">In this document</span>
            {sections.map((section) => (
              <button
                key={section.key}
                type="button"
                aria-current={lit === section.key ? "true" : undefined}
                onClick={() => jump(section.key)}
                className={cn(
                  "flex items-center gap-2 py-[5px] pr-2 text-left text-meta transition-colors duration-[160ms]",
                  lit === section.key
                    ? "border-l-2 border-ink pl-[9px] font-bold text-ink"
                    : "border-l border-hair pl-2.5 text-ink-3 hover:text-ink [&_svg]:text-ink-4",
                )}
              >
                <SectionGlyph sectionKey={section.key} />
                {section.label}
              </button>
            ))}
          </nav>
          <div ref={body} data-reading-column className="flex max-w-[72ch] flex-col gap-[22px]">
            {sections.map((section) => (
              <SectionWords key={section.key} section={section} onOpenFile={onOpenFile} />
            ))}
          </div>
        </div>
      )}
      {/* Last, folded: what Atlas read for it (live 2026-10-22 the list sat over the brief). */}
      {!!doc.sources?.records.length && <Sources records={doc.sources.records} />}
    </article>
  );
}

/** What Atlas read for a brief or document, folded under its arrow until the user opens it, each
 * record with Open it where it opens, or why not. Last on every brief: morning, before a meeting
 * and after one. */
export function Sources({
  records,
  label = "What Atlas read",
}: {
  records: readonly SourceRecord[];
  label?: string;
}) {
  const links = useLinks();
  const [open, setOpen] = useState(false);
  const listId = useId();
  const opens = (record: SourceRecord) =>
    !!record.open && ("url" in record.open || links.leads(record.open.link));
  const follow = ({ open: to }: SourceRecord) => {
    if (!to) return;
    if ("url" in to) window.atlas.links.open(to.url);
    else links.follow(to.link);
  };
  return (
    <section aria-label="Recorded sources" className="my-5 flex flex-col gap-1">
      <h3 className="label m-0">
        <button
          type="button"
          aria-expanded={open}
          aria-controls={listId}
          onClick={() => setOpen(!open)}
          className="flex items-center gap-1.5 rounded-[6px] text-left hover:text-ink"
        >
          <Icon
            name="chev"
            size="xs"
            className={cn(
              "transition-transform duration-150 motion-reduce:transition-none",
              open && "rotate-90",
            )}
          />
          {label}
          <span className="font-normal text-ink-3 tabular-nums">· {records.length}</span>
        </button>
      </h3>
      <div id={listId} hidden={!open} className="flex flex-col gap-1 pl-5">
        {records.map((record, i) => (
          <p key={`${i}-${record.title}`} className="m-0 flex items-baseline gap-2 text-meta">
            <Icon name="eye" size="xs" />
            <span>
              {record.title}
              {record.detail ? `, ${record.detail}` : ""}
              {opens(record) ? (
                <>
                  {" · "}
                  <button
                    type="button"
                    onClick={() => follow(record)}
                    className="text-faint text-ink-2 underline decoration-ink-4 underline-offset-2"
                  >
                    Open it
                  </button>
                </>
              ) : record.unavailable ? (
                <span className="text-ink-3"> · {record.unavailable}</span>
              ) : null}
            </span>
          </p>
        ))}
      </div>
    </section>
  );
}

function SectionGlyph({ sectionKey }: { sectionKey: string }) {
  const glyph = GLYPH[sectionKey];
  return glyph ? <Icon name={glyph} size="xs" /> : null;
}

function Pager({
  step,
  word,
  icon,
  onStep,
}: {
  step: DocumentStep | undefined;
  word: "Earlier" | "Later";
  icon: "left" | "right";
  onStep: (id: string) => void;
}) {
  const name = step ? `${word}: ${weekdayDateOf(new Date(step.at))}` : word;
  return (
    <Button
      variant="plain"
      size="icon-sm"
      disabled={!step}
      aria-label={name}
      title={step ? name : undefined}
      onClick={() => step && onStep(step.id)}
    >
      <Icon name={icon} size="s" />
    </Button>
  );
}

export function SectionWords({
  section,
  onOpenFile,
}: {
  section: ReaderSection;
  onOpenFile: (file: DocFile) => void;
}) {
  const glyph = GLYPH[section.key];
  // A section without a label (an engine brief is one section of its own Markdown) draws none.
  const label = section.label ? <h3 className="label m-0">{section.label}</h3> : null;
  return (
    <section
      data-key={section.key}
      className={cn(
        "flex scroll-mt-4 flex-col gap-2",
        section.alarm && "rounded-inset bg-deny-soft px-3.5 py-3",
      )}
    >
      {glyph ? (
        <header className="flex items-center gap-2.5">
          <span
            className={cn(
              "grid size-[26px] place-items-center rounded-[6px]",
              section.key === "first_move" ? "bg-ink text-paper-2" : "bg-paper-3 text-ink-2",
            )}
          >
            <Icon name={glyph} size="s" />
          </span>
          {label}
        </header>
      ) : (
        label
      )}
      {section.files ? (
        <SectionFiles files={section.files} onOpenFile={onOpenFile} />
      ) : section.md ? (
        <Markdown text={section.md} inner />
      ) : (
        (section.lines ?? []).map((line, i) => (
          <p key={`${i}-${line}`} className={cn("m-0", i === 0 && "font-bold text-ink")}>
            {line}
          </p>
        ))
      )}
    </section>
  );
}

/** A section's files, each a row: a picture opens large over the page, with ‹ › to the section's
 * other pictures; any other file where `onOpenFile` takes it. */
function SectionFiles({
  files,
  onOpenFile,
}: {
  files: DocFile[];
  onOpenFile: (file: DocFile) => void;
}) {
  const sources = useSources();
  const [viewing, setViewing] = useState<number | null>(null);
  const pictures = files.filter((file) => isPictureNamed(file.name));
  return (
    <>
      <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
        {files.map((file) => (
          <li key={file.id}>
            <button
              data-raw="row"
              type="button"
              onClick={() =>
                pictures.includes(file) ? setViewing(pictures.indexOf(file)) : onOpenFile(file)
              }
              className="flex w-full items-center gap-2.5 rounded-inset border border-hair bg-paper-2 px-3 py-2 text-left hover:bg-paper-3 active:scale-[0.97]"
            >
              <Icon name={pictures.includes(file) ? "camera" : "file"} size="s" />
              <span className="min-w-0 flex-1 truncate">{file.name}</span>
              <Icon name="right" size="xs" />
            </button>
          </li>
        ))}
      </ul>
      {viewing !== null && (
        <PictureViewer
          pictures={pictures.map((file) => viewedPicture(sources, file))}
          at={viewing}
          onClose={() => setViewing(null)}
        />
      )}
    </>
  );
}

/** The section in view, for the index's full-ink row: none while the whole document fits on one
 * screen, since one lit row would read as "only this part is showing". */
function useSectionInView(
  body: RefObject<HTMLDivElement | null>,
  sections: readonly ReaderSection[],
): string | null {
  const [inView, setInView] = useState<string | null>(sections[0]?.key ?? null);
  const [fits, setFits] = useState(true);
  useLayoutEffect(() => {
    const root = body.current;
    const page = root?.closest("main") ?? document.documentElement;
    if (!root) return;
    const measure = () => setFits(root.offsetHeight <= page.clientHeight);
    measure();
    const sized = new ResizeObserver(measure);
    sized.observe(root);
    sized.observe(page);
    return () => sized.disconnect();
  }, [body]);
  useEffect(() => {
    const root = body.current;
    if (!root || typeof IntersectionObserver === "undefined") return;
    const seen = new IntersectionObserver(
      (entries) => {
        const top = entries
          .filter((entry) => entry.isIntersecting)
          .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
        if (top?.target instanceof HTMLElement) setInView(top.target.dataset.key ?? null);
      },
      { rootMargin: "0px 0px -60% 0px" },
    );
    for (const el of root.querySelectorAll("[data-key]")) seen.observe(el);
    return () => seen.disconnect();
  }, [body, sections]);
  return fits ? null : inView;
}

/** A document that is a file Atlas made: its keys (Download, and Open the chat for a chat's) and its
 * preview, as the side pane draws them. A routine's report opens its routine instead, above. */
function DocumentFile({
  id,
  fromRoutine,
  session,
}: {
  id: string;
  fromRoutine: boolean;
  session: string | undefined;
}) {
  const file = useFile(id);
  if (file.isError)
    return <p className="m-0 text-faint text-ink-3">Atlas can&apos;t open this file right now.</p>;
  if (!file.data)
    return file.data === null ? (
      <p className="m-0 text-faint text-ink-3">This file isn&apos;t kept any more.</p>
    ) : (
      <Skeleton />
    );
  return (
    <div className="flex flex-col gap-4">
      <FileKeys file={file.data} removable={false} chatLink={!fromRoutine} chat={session} />
      <FileBody file={file.data} />
    </div>
  );
}
