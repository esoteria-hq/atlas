// A document's row and what a list keeps, shared by the Documents list drawn whole and drawn long.
import { useId, useState } from "react";
import type { DocSummary } from "../../api/documents";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { ROVING_ROW } from "../../components/use-roving-list";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { HomeRow } from "../home";
import { type DocTab, docIcon, headingOf, KEEPS, topLine } from "./documents-words";
import { titleLook, unreadName } from "./unread-look";

export function DocRow({
  doc,
  when,
  onOpen,
}: {
  doc: DocSummary;
  when: string;
  onOpen: (id: string) => void;
}) {
  const read = doc.readAt !== null;
  const heading = headingOf(doc);
  const line = doc.line || doc.origin?.from || "";
  return (
    <HomeRow
      listKey={`doc:${doc.id}`}
      icon={docIcon(doc)}
      title={
        <span className="inline-flex min-w-0 items-center gap-2">
          {!read && <span aria-hidden="true" className="size-1.5 flex-none rounded-full bg-ink" />}
          <span className={cn("truncate", titleLook(read))}>{heading}</span>
        </span>
      }
      line={line || undefined}
      end={<span className="text-faint text-ink-3 tabular-nums">{when}</span>}
      label={unreadName(heading, !read)}
      description={[topLine(doc), doc.origin?.from, doc.line, when].filter(Boolean).join(", ")}
      onOpen={() => onOpen(doc.id)}
    />
  );
}

export function Keeps({ tab, text }: { tab: DocTab; text?: string | undefined }) {
  const navigator = useNavigator();
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <div className="flex flex-col gap-1.5 pt-1">
      <button
        type="button"
        data-raw="row"
        {...ROVING_ROW}
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
        className="inline-flex w-fit items-center gap-1.5 rounded-[6px] py-1 text-left text-faint text-ink-3 transition-colors hover:text-ink"
      >
        <Icon
          name="chev"
          size="xs"
          className={cn(
            "transition-transform duration-150 motion-reduce:transition-none",
            open && "rotate-90",
          )}
        />
        How long documents stay
      </button>
      <p
        id={id}
        hidden={!open}
        className="m-0 flex flex-wrap items-center gap-x-3 gap-y-1 pl-4 text-faint text-ink-3"
      >
        {text ?? KEEPS[tab]}
        {(tab === "all" || tab === "meeting") && (
          <Button variant="ghost" size="sm" onClick={() => navigator.go("calendar")}>
            <Icon name="cal" size="xs" />
            Open Calendar
          </Button>
        )}
      </p>
    </div>
  );
}
