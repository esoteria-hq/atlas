// Other ways in: files the user hands Atlas directly, each once.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/ConnectorsScreen.tsx `DropTile`.
import { useStore } from "@nanostores/react";
import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useId, useRef, useState } from "react";
import { useWaysIn, WAYS_IN_KEY } from "../../api/connectors";
import { PEOPLE_KEY } from "../../api/people";
import { useSources } from "../../api/sources";
import { Icon } from "../../components/icon";
import { Section } from "../../components/page";
import { toast } from "../../components/toast";
import { clockOf } from "../../lib/time";
import { type Handed, useConnectorsStore } from "../../store/connectors";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import { HomeRow, HomeRows } from "../home";
import {
  csvLanded,
  csvLine,
  type DropKind,
  LINKEDIN_EXPORT_URL,
  linkedInLanded,
  linkedInLine,
  linkedInStatus,
  takeFile,
} from "./drop-words";

export function OtherWaysIn() {
  const ways = useWaysIn().data;
  const store = useConnectorsStore();
  const handed = useStore(store.$handed);
  const take = useTake(store.hand);
  const [over, setOver] = useState<DropKind | null>(null);
  const [howTo, setHowTo] = useState(false);
  const howId = useId();
  if (!ways || (!ways.csv && !ways.linkedIn)) return null;
  const csvSaid = handed.find((h) => h.kind === "csv")?.said;
  const linkedInSaid = handed.find((h) => h.kind === "linkedIn")?.said;
  const { linkedIn } = ways;
  const box = (kind: DropKind) => ({
    over: over === kind,
    onOver: (on: boolean) => setOver(on ? kind : null),
    onFiles: (files: FileList | null) => void take(kind, files),
  });
  return (
    <Section label="Other ways in" anchor="files">
      <HomeRows>
        {ways.csv && (
          <DropRow
            title="Drop a contacts CSV"
            accept=".csv,text/csv,.tsv,text/tab-separated-values"
            line={csvSaid ?? "From any CRM export, with an email or name column."}
            said="From any CRM export, with an email or name column. Atlas checks it against your Rolodex and adds who's new, with their companies and deals."
            {...box("csv")}
          />
        )}
        {linkedIn && (
          <DropRow
            title="Drop your LinkedIn connections"
            accept=".zip,application/zip,.csv,text/csv"
            line={
              <>
                <span className="block truncate">{linkedInStatus(linkedIn)}</span>
                {linkedInSaid && <span className="block whitespace-normal">{linkedInSaid}</span>}
              </>
            }
            said="The file LinkedIn lets you download. Atlas adds who you know to your Rolodex and, from a fresh one, notices who changed jobs."
            after={
              <button
                type="button"
                aria-expanded={howTo}
                aria-controls={howId}
                onClick={() => setHowTo(!howTo)}
                className="inline-flex items-center gap-1 rounded-[6px] text-faint whitespace-nowrap text-ink-3 transition-colors hover:text-ink"
              >
                How to get the file
                <Icon name={howTo ? "down" : "chev"} size="xs" />
              </button>
            }
            {...box("linkedIn")}
          />
        )}
        {linkedIn && (
          <li id={howId} hidden={!howTo} className="pt-1 pb-2">
            <p className="m-0 text-faint text-ink-3">
              LinkedIn lets no app read your connections, but it lets you download them:{" "}
              <button
                type="button"
                className="text-ink underline underline-offset-2"
                onClick={() => window.atlas.links.open(LINKEDIN_EXPORT_URL)}
              >
                ask LinkedIn for your data
              </button>{" "}
              (Settings, Data privacy, Get a copy of your data) with Connections ticked, then drop
              the zip it emails you here as it came. Atlas reads only who you know, where they work
              and since when.
            </p>
          </li>
        )}
      </HomeRows>
      {handed.length > 0 && (
        <ul aria-label="Files you handed Atlas" className="m-0 flex list-none flex-col p-0">
          {handed.map((h, i) => (
            <li key={i} className="flex items-center gap-3 border-b border-hair-2 py-2.5">
              <span className="grid size-[30px] flex-none place-items-center rounded-[10px] bg-paper-3 text-ink-2">
                <Icon name="people" size="s" />
              </span>
              <span className="flex min-w-0 flex-1 flex-col">
                <b className="truncate" title={h.name}>
                  {h.name}
                </b>
                <span className="text-faint text-ink-3">{h.said}</span>
              </span>
              <span className="text-faint text-ink-3">{h.at}</span>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

function useTake(log: (handed: Handed) => void) {
  const sources = useSources();
  const queries = useQueryClient();
  const navigator = useNavigator();
  const offline = useOffline();
  const toRolodex = { label: "Open the Rolodex", onClick: () => navigator.go("rolodex") };
  return async (kind: DropKind, files: ArrayLike<File> | null) => {
    const f = takeFile(kind, files);
    if (typeof f === "string") return toast(f);
    if (offline) return toast("Atlas hasn't answered yet. Drop it again when it's back.");
    const at = clockOf(new Date());
    try {
      if (kind === "linkedIn") {
        const r = await sources.addLinkedInConnections(f);
        if ("refused" in r) return toast(`${f.name}: ${r.refused}`);
        log({ kind, name: f.name, at, said: linkedInLine(r) });
        void queries.invalidateQueries({ queryKey: WAYS_IN_KEY });
        if (!linkedInLanded(r)) return toast(`${f.name}: ${linkedInLine(r)}`);
        toast(`Your LinkedIn connections are handed in. ${linkedInLine(r)}`, { action: toRolodex });
        void queries.invalidateQueries({ queryKey: PEOPLE_KEY });
        return;
      }
      const r = await sources.addFromCsv(f);
      if ("refused" in r) return toast(`${f.name}: ${r.refused}`);
      log({ kind, name: f.name, at, said: csvLine(r) });
      if (!csvLanded(r)) return toast(`${f.name}: ${csvLine(r)}`);
      toast(`${f.name}: ${csvLine(r)}`, { action: toRolodex });
      void queries.invalidateQueries({ queryKey: PEOPLE_KEY });
    } catch {
      toast(`Atlas couldn't take ${f.name}. Nothing was stored.`);
    }
  };
}

function DropRow({
  title,
  accept,
  line,
  said,
  after,
  over,
  onOver,
  onFiles,
}: {
  title: string;
  accept: string;
  line: ReactNode;
  said: string;
  after?: ReactNode;
  over: boolean;
  onOver: (on: boolean) => void;
  onFiles: (files: FileList | null) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <HomeRow
      title={title}
      line={line}
      label={title}
      description={said}
      onOpen={() => input.current?.click()}
      className={over ? "raise" : undefined}
      afterRoom={after ? "pr-[150px]" : "pr-3"}
      after={
        <>
          {after}
          <input
            ref={input}
            type="file"
            accept={accept}
            hidden
            tabIndex={-1}
            aria-label={title}
            onChange={(event) => {
              onFiles(event.currentTarget.files);
              event.currentTarget.value = "";
            }}
          />
        </>
      }
      item={{
        onDragOver: (event) => {
          event.preventDefault();
          onOver(true);
        },
        onDragLeave: () => onOver(false),
        onDrop: (event) => {
          event.preventDefault();
          onOver(false);
          onFiles(event.dataTransfer.files);
        },
      }}
    />
  );
}
