// A document's row and what a list keeps, shared by the Documents list drawn whole and drawn long.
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
      label={unreadName(heading, !read)}
      description={[topLine(doc), doc.from, doc.line, when].filter(Boolean).join(", ")}
      onOpen={() => onOpen(doc.id)}
    />
  );
}

export function Keeps({ tab, text }: { tab: DocTab; text?: string }) {
  const navigator = useNavigator();
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <div className="flex flex-col gap-1.5">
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
