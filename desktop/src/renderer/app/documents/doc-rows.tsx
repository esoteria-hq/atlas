// A document's row, the Library's own, and what a list keeps, shared by the
// Documents list drawn whole and drawn long.
import { useId, useState } from "react";
import type { DocSummary } from "../../api/documents";
import { DayLeaf } from "../../components/face";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { ROVING_ROW } from "../../components/use-roving-list";
import type { DayNamed } from "../../lib/shelf-days";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { ShelfRow } from "../library";
import {
  type DocTab,
  docIcon,
  headingOf,
  KEEPS,
  kindName,
  tabOf,
  topLine,
} from "./documents-words";
import { unreadName } from "./unread-look";

/** A day over its documents: its leaf and its name, as the Library's shelf says it. */
export function DayHead({ label, leaf }: DayNamed) {
  return (
    <span className="inline-flex items-center gap-2">
      <DayLeaf {...leaf} />
      {label}
    </span>
  );
}

export function DocRow({
  doc,
  when,
  onOpen,
}: {
  doc: DocSummary;
  when: string;
  onOpen: (id: string) => void;
}) {
  const unread = doc.readAt === null;
  const heading = headingOf(doc);
  return (
    <ShelfRow
      id={`doc:${doc.id}`}
      icon={docIcon(doc)}
      title={heading}
      line={doc.line}
      from={
        // Two of one meeting go by one name.
        tabOf(doc) === "meeting" ? kindName(doc) : doc.line ? null : doc.origin?.from
      }
      when={when}
      unread={unread}
      label={unreadName(heading, unread)}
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
