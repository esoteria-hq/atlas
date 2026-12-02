// A document's row and what a list keeps, shared by the Documents list drawn whole
// (DocumentList.tsx) and drawn long (DocumentsLong.tsx), in the FE pass's look (merge B1: ours,
// replacing main's copies). The row is Home's shared row (R51, R66, R101): two lines, the heading
// over the document's own first line; where it came from, the kind word and the time are said by
// the mark and the row's name and description; `when` ends the row, shown on the row you are on.
// Never raised at rest: unread is its title's weight.
import { useId, useState } from "react";
import type { DocSummary } from "../../api/documents";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { useNavigator } from "../../store/nav";
import { FoldRow, HomeRow, HomeRows, ROW_TIME } from "../home";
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
  const line = doc.line || doc.from || "";
  return (
    <HomeRow
      listKey={`doc:${doc.id}`}
      icon={docIcon(doc)}
      title={<span className={titleLook(read)}>{heading}</span>}
      line={line || undefined}
      end={<span className={ROW_TIME}>{when}</span>}
      // Its printed heading, word for word, then its state (R120, R136); its kind is in the
      // description (`topLine`).
      label={unreadName(heading, !read)}
      description={[topLine(doc), doc.from, doc.line, when].filter(Boolean).join(", ")}
      onOpen={() => onOpen(doc.id)}
    />
  );
}

/** What a list keeps, folded at the page's foot under one text key (REDESIGN-R5 15), closed at
 * rest; Everything and Meetings point to the Calendar from inside it. Opening it moves nothing
 * above it. */
export function Keeps({ tab, text }: { tab: DocTab; text?: string }) {
  const navigator = useNavigator();
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <div className="flex flex-col gap-1.5">
      {/* R99: the one fold row, 44 px, its chevron. */}
      <HomeRows>
        <FoldRow
          words="How long documents stay"
          expanded={open}
          controls={id}
          indent={false}
          onOpen={() => setOpen(!open)}
        />
      </HomeRows>
      <p
        id={id}
        hidden={!open}
        className="m-0 flex flex-wrap items-center gap-x-3 gap-y-1 text-faint text-ink-3"
      >
        {text ?? KEEPS[tab]}
        {(tab === "all" || tab === "meeting") && (
          <Button size="sm" onClick={() => navigator.go("calendar")}>
            <Icon name="cal" size="xs" />
            Open Calendar
          </Button>
        )}
      </p>
    </div>
  );
}
