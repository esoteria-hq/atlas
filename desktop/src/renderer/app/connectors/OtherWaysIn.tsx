// Other ways in: files the user hands Atlas directly, each once, at the end of Connectors' lane. A
// file dragged over the window brings the lane here, so it can be let go wherever it came in.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/ConnectorsScreen.tsx `DropTile`.
import { useStore } from "@nanostores/react";
import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useId, useRef, useState } from "react";
import { useWaysIn, WAYS_IN_KEY } from "../../api/connectors";
import { PEOPLE_KEY } from "../../api/people";
import { useConnectorsApi } from "../../api/engine-connectors";
import { useRepZone } from "../../api/settings";
import { Icon, type IconName } from "../../components/icon";
import { lightOfIcon } from "../../components/icon-light";
import { Plate } from "../../components/plate";
import { toast } from "../../components/toast";
import { WalkGroup } from "../../components/walk";
import { clockIn } from "../../lib/day-clock";
import { cn } from "../../lib/utils";
import { type Handed, useConnectorsStore } from "../../store/connectors";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import { nextFrame } from "../../lib/timers";
import { useFileOverWindow } from "../../lib/use-file-over-window";
import { walkToStop } from "../../lib/use-lane-stop";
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

export const WAYS_STOP = "Other ways in";

export function useWaysInShown(): boolean {
  const ways = useWaysIn().data;
  return !!ways && (ways.csv || !!ways.linkedIn);
}

export function OtherWaysIn() {
  const ways = useWaysIn().data;
  const zone = useRepZone();
  const store = useConnectorsStore();
  const handed = useStore(store.$handed);
  const take = useTake(store.hand);
  const coming = useFileOverWindow(() => walkToStop(WAYS_STOP));
  const [over, setOver] = useState<DropKind | null>(null);
  const [howTo, setHowTo] = useState(false);
  const howId = useId();
  if (!ways || (!ways.csv && !ways.linkedIn)) return null;
  const lastSaid = handed.find((h) => !/linkedin/i.test(h.name))?.said ?? null;
  const { linkedIn } = ways;
  const box = (kind: DropKind) => ({
    coming,
    over: over === kind,
    onOver: (on: boolean) => setOver(on ? kind : null),
    onFiles: (files: FileList | null) => void take(kind, files),
  });
  return (
    <div data-ui-anchor="files" className="flex min-h-0 flex-none">
      <WalkGroup name={WAYS_STOP} className="lane-tiles">
        {ways.csv && (
          <DropLeaf
            icon="upload"
            title="Drop a contacts CSV"
            accept=".csv,text/csv,.tsv,text/tab-separated-values"
            line={lastSaid ?? "From any CRM export, with an email or name column."}
            said="From any CRM export, with an email or name column. Atlas checks it against People and adds who's new, with their companies and deals."
            {...box("csv")}
          />
        )}
        {linkedIn && (
          <DropLeaf
            icon="people"
            title="Drop your LinkedIn connections"
            accept=".zip,application/zip,.csv,text/csv"
            line={linkedInStatus(linkedIn, zone) || "The file LinkedIn lets you download."}
            said="The file LinkedIn lets you download. Atlas adds who you know to People and, from a fresh one, notices who changed jobs."
            after={
              <button
                type="button"
                aria-expanded={howTo}
                aria-controls={howId}
                onClick={() => {
                  setHowTo(!howTo);
                  // It opens beside its card, past the lane's end, so the lane goes to show it.
                  if (!howTo) nextFrame(() => walkToStop(WAYS_STOP));
                }}
                className="inline-flex items-center gap-1 rounded-[6px] text-faint whitespace-nowrap text-ink-3 transition-colors hover:text-ink"
              >
                How to get the file
                <Icon name={howTo ? "x" : "chev"} size="xs" />
              </button>
            }
            {...box("linkedIn")}
          />
        )}
        {linkedIn && (
          <div
            id={howId}
            hidden={!howTo}
            className="lane-tall flex w-[236px] flex-col justify-end pb-4 pl-3 [&[hidden]]:hidden"
          >
            <p className="m-0 text-meta text-ink-2">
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
          </div>
        )}
        {handed.length > 0 && (
          <ul
            aria-label="Files you handed Atlas"
            className="lane-tall m-0 flex w-[272px] list-none flex-col overflow-y-auto p-0 pl-3"
          >
            {handed.map((h, i) => (
              <li key={i} className="flex flex-col border-b border-hair-2 py-3 first:pt-0">
                <span className="flex items-baseline gap-3">
                  <b className="min-w-0 flex-1 truncate" title={h.name}>
                    {h.name}
                  </b>
                  <span className="flex-none text-faint text-ink-3">{h.at}</span>
                </span>
                <span className="text-faint text-ink-3">{h.said}</span>
              </li>
            ))}
          </ul>
        )}
      </WalkGroup>
    </div>
  );
}

function useTake(log: (handed: Handed) => void) {
  const zone = useRepZone();
  const connectorsApi = useConnectorsApi();
  const queries = useQueryClient();
  const navigator = useNavigator();
  const offline = useOffline();
  const toRolodex = { label: "Open People", onClick: () => navigator.go("rolodex") };
  return async (kind: DropKind, files: ArrayLike<File> | null): Promise<void> => {
    const f = takeFile(kind, files);
    if (typeof f === "string") {
      toast(f);
      return;
    }
    if (offline) {
      toast("Atlas hasn't answered yet. Drop it again when it's back.");
      return;
    }
    const at = clockIn(Date.now(), zone);
    try {
      if (kind === "linkedIn") {
        const r = await connectorsApi.addLinkedInConnections(f);
        if ("refused" in r) {
          toast(`${f.name}: ${r.refused}`);
          return;
        }
        log({ name: f.name, at, said: linkedInLine(r) });
        void queries.invalidateQueries({ queryKey: WAYS_IN_KEY });
        if (!linkedInLanded(r)) {
          toast(`${f.name}: ${linkedInLine(r)}`);
          return;
        }
        toast(`Your LinkedIn connections are handed in. ${linkedInLine(r)}`, { action: toRolodex });
        void queries.invalidateQueries({ queryKey: PEOPLE_KEY });
        return;
      }
      const r = await connectorsApi.addFromCsv(f);
      if ("refused" in r) {
        toast(`${f.name}: ${r.refused}`);
        return;
      }
      log({ name: f.name, at, said: csvLine(r) });
      if (!csvLanded(r)) {
        toast(`${f.name}: ${csvLine(r)}`);
        return;
      }
      toast(`${f.name}: ${csvLine(r)}`, { action: toRolodex });
      void queries.invalidateQueries({ queryKey: PEOPLE_KEY });
    } catch {
      toast(`Atlas couldn't take ${f.name}. Nothing was stored.`);
    }
  };
}

function DropLeaf({
  icon,
  title,
  accept,
  line,
  said,
  after,
  coming,
  over,
  onOver,
  onFiles,
}: {
  icon: IconName;
  title: string;
  accept: string;
  line: string;
  said: string;
  after?: ReactNode;
  /** A file is over the window, not yet over a leaf. */
  coming: boolean;
  over: boolean;
  onOver: (on: boolean) => void;
  onFiles: (files: FileList | null) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const described = useId();
  return (
    <div
      data-walk-item={lightOfIcon(icon) ?? ""}
      className="relative flex w-[272px]"
      onDragOver={(event) => {
        event.preventDefault();
        onOver(true);
      }}
      onDragLeave={() => onOver(false)}
      onDrop={(event) => {
        event.preventDefault();
        onOver(false);
        onFiles(event.dataTransfer.files);
      }}
    >
      <button
        data-raw="row"
        data-roving=""
        type="button"
        aria-label={title}
        aria-describedby={described}
        onClick={() => input.current?.click()}
        className={cn(
          "leaf drop-leaf flex w-full flex-col items-start justify-between gap-3 rounded-paper-2 p-4 text-left",
          after && "pb-11",
          coming && "outline-2 -outline-offset-2 outline-hair outline-dashed",
          over && "-translate-y-1 shadow-(--shadow-raise) outline-ink",
        )}
      >
        <Plate icon={icon} size="m" />
        <span className="flex w-full min-w-0 flex-col gap-0.5">
          <span className="text-title leading-[1.25] font-medium text-ink">{title}</span>
          <span className="line-clamp-2 text-meta text-ink-3">{line}</span>
        </span>
      </button>
      <span id={described} hidden>
        {said}
      </span>
      {after && <span className="absolute bottom-4 left-4 flex items-center">{after}</span>}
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
    </div>
  );
}
