// Make: the title, the make box holding focus on arrival, then what Atlas made.
import { useStore } from "@nanostores/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useEngine } from "../../api/engine-context";
import { useModelOff } from "../../api/health";
import { ALL_PUBLISHED_KEY, allPublishedQuery } from "../../api/published-files";
import { Orb } from "../../components/orb/Orb";
import { Page } from "../../components/page";
import { every, nextFrame } from "../../lib/timers";
import { useNow } from "../../lib/use-now";
import { useSaid } from "../../components/say";
import { useConversationTarget } from "../../store/conversation";
import { useNavigator } from "../../store/nav";
import { useReach } from "../../store/reach";
import {
  jobWorks,
  startSession,
  useChatStores,
  useSessionsWaitingOnUser,
  useTasks,
} from "../session";
import { useSkills } from "../../api/skills";
import { newestOf, SiteView, useSite } from "./sites";
import { useScreenMeta } from "../shell/screen-meta";
import { areaLabel } from "../work";
import { Gallery, type GalleryRead } from "./Gallery";
import {
  ANY,
  askOf,
  DEFAULT_RATIO,
  kindById,
  kindsFor,
  type MakeKind,
  makingWord,
  type Ratio,
  RATIOS,
  sentenceKind,
  TOOL_SKILL,
} from "./kinds";
import { forgetMade, type MadeHere, useMadeHere } from "./made-here";
import { MakeBox, referencesOf } from "./MakeBox";
import { aboutVersion, MAKE_WORDS, makingLine } from "./make-words";
import { PieceView } from "./PieceView";
import type { CanvasSelection } from "../../../contract/generated";
import { chatOf, openFile } from "../../api/published-files";
import { PieceCanvas } from "../files/PieceCanvas";
import { YourLook } from "./YourLook";
import { MAKE_READS, type MakeReads, useBrandKit, useServedKinds } from "./served";
import { type Piece, piecesFrom, waitingMakes } from "./pieces";
import { sendToPiece, startPiece } from "./start-piece";

const CLICK_ONLY_WORDS = [
  MAKE_WORDS.remove,
  MAKE_WORDS.removeForGood,
  MAKE_WORDS.saveToDrive,
  MAKE_WORDS.teach,
];
const CLICK_ONLY = /^(delete|remove|save (it )?to (my )?drive|teach)\b/i;

export const MAKING_EVERY_MS = 3_000;

export function MakePage({ reads = MAKE_READS }: { reads?: MakeReads } = {}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const { chat, sessions } = useChatStores();
  const offline = useStore(useReach().$reach) === "offline";
  const modelOff = useModelOff();
  const now = useNow(60_000);
  const toolOffered = (useSkills().data ?? []).some(
    (skill) => skill.name === TOOL_SKILL && skill.enabled === true && skill.problem === null,
  );
  const kinds = kindsFor(useServedKinds(reads.makeKinds), true, toolOffered);
  const kit = useBrandKit(reads.brand);
  const [kind, setKind] = useState<MakeKind>(ANY);
  const [ratio, setRatio] = useState<Ratio>(DEFAULT_RATIO);
  const [words, setWords] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [again, setAgain] = useState<string | null>(null);
  const references = referencesOf(files, setFiles, refusal, setRefusal);
  const field = useRef<HTMLTextAreaElement>(null);

  const read = useQuery(allPublishedQuery(engine));
  const madeHere = useMadeHere();
  const published = read.data?.files ?? [];
  const pieces = piecesFrom(published, madeHere);
  const waiting = waitingMakes(madeHere, published);
  const [ended, setEnded] = useState<ReadonlySet<string>>(new Set());
  const asking = useSessionsWaitingOnUser(
    waiting.flatMap((made) => (made.session && !made.failed ? [made.session] : [])),
  );
  const making = waiting.filter(
    (made) => !made.failed && !ended.has(made.id) && !(made.session && asking.has(made.session)),
  );
  const navigator = useNavigator();
  const openId = useStore(navigator.$nav).view?.piece || null;
  const siteId = useStore(navigator.$nav).view?.site || null;
  const site = useSite(siteId);
  const opened = openId ? (pieces.find((piece) => piece.id === openId) ?? null) : null;
  const [selected, setSelected] = useState<string | null>(null);
  const shownId =
    opened && selected && opened.versions.some((one) => one.id === selected)
      ? selected
      : (opened?.versions[0]?.id ?? null);
  const shownFile = opened?.versions.find((one) => one.id === shownId) ?? null;
  const make = areaLabel("make");
  const openFace = opened?.versions[0];
  useScreenMeta(
    openFace
      ? { crumbs: [[make], [openFace.name]], back: () => close() }
      : siteId
        ? { crumbs: [[make], [siteId]], back: () => closeSite(siteId) }
        : { crumbs: [[make]] },
  );
  const [changing, setChanging] = useState<{ session: string; count: number } | null>(null);
  const [picked, setPicked] = useState<CanvasSelection | null>(null);
  const change = useChangeWatch(changing?.session ?? null);
  if (changing && opened && opened.versions.length > changing.count) {
    setChanging(null);
    setSelected(opened.versions[0]?.id ?? null);
  } else if (changing && change === "ended") setChanging(null);
  const scrollAt = useRef(0);
  const galleryRead: GalleryRead = read.isError ? "failed" : read.isPending ? "loading" : "ready";

  const reopened = useStore(navigator.$nav).opened;
  useEffect(() => {
    const active = document.activeElement;
    if (active && active !== document.body && active.tagName !== "MAIN" && active.closest("main"))
      return;
    field.current?.focus({ preventScroll: true });
  }, [reopened]);

  const { refetch } = read;
  const reading = making.length > 0 || !!changing;
  useEffect(() => {
    if (!reading) return;
    return every(MAKING_EVERY_MS, () => {
      if (document.visibilityState === "visible") void refetch();
    });
  }, [reading, refetch]);

  const leaving = useRef<{ ended: ReadonlySet<string>; waiting: readonly MadeHere[] }>({
    ended,
    waiting,
  });
  useEffect(() => {
    leaving.current = { ended, waiting };
  });
  useEffect(
    () => () => {
      const { ended: gone, waiting: still } = leaving.current;
      const ids = still.filter((made) => made.failed || gone.has(made.id)).map((made) => made.id);
      if (ids.length) forgetMade(queries, new Set(ids));
    },
    [queries],
  );

  const onEnded = async (id: string) => {
    await queries.refetchQueries({ queryKey: ALL_PUBLISHED_KEY });
    setEnded((was) => new Set([...was, id]));
  };

  const changeSite = (text: string): boolean => {
    const job = site ? newestOf(site) : null;
    if (!job || !sendToPiece({ engine }, job.session_id, text.trim(), () => undefined))
      return false;
    setWords("");
    return true;
  };

  const start = () => {
    if (opened) return changeOpened();
    if (site) return changeSite(words);
    if (sentenceKind(kind)) {
      if (!startSession(chat, navigator, askOf(kind, words))) return;
      setWords("");
      setKind(ANY);
      return;
    }
    const made = startPiece(
      { engine, queries, refreshChats: () => void sessions.refresh() },
      { kind, ratio, words, files: kind.id === "picture" ? files : [], after: again ?? undefined },
    );
    if (!made) return;
    setWords("");
    references.clear();
  };

  useConversationTarget("page", (said) => {
    if (CLICK_ONLY.test(said.trim())) return { refused: MAKE_WORDS.needsAClick };
    if (offline || modelOff) return false;
    if (site) return changeSite(said) ? { acted: MAKE_WORDS.changing } : false;
    if (opened) {
      const face = opened.versions[0];
      if (!face) return false;
      const shown = opened.versions.find((one) => one.id === shownId) ?? face;
      const text = shown.id === face.id ? said.trim() : aboutVersion(shown.name, said.trim());
      if (!sendToPiece({ engine }, chatOf(face), text, () => setChanging(null), picked))
        return false;
      setChanging({ session: chatOf(face), count: opened.versions.length });
      setPicked(null);
      return { acted: MAKE_WORDS.changing };
    }
    const made = startPiece(
      { engine, queries, refreshChats: () => void sessions.refresh() },
      { kind: ANY, ratio: DEFAULT_RATIO, words: said, files: [] },
    );
    return made ? { acted: MAKE_WORDS.making } : false;
  });
  const newestPiece = pieces[0];
  useSaid([
    ...(newestPiece
      ? [
          {
            words: MAKE_WORDS.showLast,
            effect: "goes" as const,
            doing: "Opening it",
            run: () => open(newestPiece),
          },
        ]
      : []),
    ...(opened
      ? [
          {
            words: MAKE_WORDS.downloadIt,
            doing: "Downloading it",
            run: () => document.querySelector<HTMLButtonElement>("[data-main-key]")?.click(),
          },
          ...CLICK_ONLY_WORDS.map((words) => ({ words, clickOnly: true, run: () => undefined })),
        ]
      : []),
  ]);

  const teach = () => {
    setKind(ANY);
    setWords(MAKE_WORDS.teachStarts);
    nextFrame(() => {
      const box = field.current;
      if (!box) return;
      box.focus();
      box.setSelectionRange(box.value.length, box.value.length);
    });
  };

  const tryAgain = (made: MadeHere) => {
    setAgain(made.id);
    setKind(kindById(made.kind, kinds));
    setRatio(RATIOS.find((one) => one === made.ratio) ?? DEFAULT_RATIO);
    setWords(made.words);
    field.current?.focus();
  };

  const changeOpened = () => {
    const face = opened?.versions[0];
    const shown = opened?.versions.find((one) => one.id === shownId);
    if (!opened || !face || !shown) return;
    const text = shown.id === face.id ? words.trim() : aboutVersion(shown.name, words.trim());
    if (!sendToPiece({ engine }, chatOf(face), text, () => setChanging(null), picked)) return;
    setChanging({ session: chatOf(face), count: opened.versions.length });
    setWords("");
    setPicked(null);
  };

  const replyFromCanvas = (text: string) => {
    const face = opened?.versions[0];
    if (!opened || !face) return;
    if (!sendToPiece({ engine }, chatOf(face), text, () => setChanging(null), picked)) return;
    setChanging({ session: chatOf(face), count: opened.versions.length });
    setPicked(null);
  };

  const open = (piece: Piece) => {
    scrollAt.current = document.querySelector("main")?.scrollTop ?? 0;
    setSelected(null);
    navigator.remember({ piece: piece.id });
  };

  const close = (focusId: string | null = openId) => {
    navigator.remember({ piece: "" });
    setChanging(null);
    setPicked(null);
    nextFrame(() => {
      const main = document.querySelector("main");
      const tile = focusId
        ? document.querySelector<HTMLElement>(`[data-piece="${CSS.escape(focusId)}"]`)
        : null;
      tile?.focus({ preventScroll: true });
      const place = () => {
        if (main && main.scrollTop !== scrollAt.current) main.scrollTop = scrollAt.current;
      };
      place();
      nextFrame(place);
    });
  };

  const closeSite = (name: string) => {
    navigator.remember({ site: "" });
    nextFrame(() =>
      document
        .querySelector<HTMLElement>(`[data-site="${CSS.escape(name)}"]`)
        ?.focus({ preventScroll: true }),
    );
  };

  const deleted = () => {
    const at = pieces.findIndex((piece) => piece.id === openId);
    const next = pieces[at + 1] ?? pieces[at - 1];
    close(next?.id ?? null);
  };

  const newest = making[0];
  return (
    <Page
      title={areaLabel("make")}
      measure="wide"
      line={newest ? <MakingLine text={makingLine(makingWord(newest.kind))} /> : undefined}
    >
      <MakeBox
        kinds={kinds}
        kind={kind}
        onKind={setKind}
        ratio={ratio}
        onRatio={setRatio}
        words={words}
        onWords={setWords}
        references={references}
        onSubmit={start}
        disabled={offline || modelOff}
        changing={!!opened || !!site}
        holds={site?.name ?? null}
        fieldRef={field}
        picked={picked}
        onUnpick={() => setPicked(null)}
      />
      {opened && shownId ? (
        <PieceView
          piece={opened}
          selected={shownId}
          onSelect={setSelected}
          changing={!!changing}
          onClose={() => close()}
          onDeleted={deleted}
          onAsk={() => field.current?.focus()}
          canvas={
            shownFile && (
              <PieceCanvas
                file={openFile(shownFile)}
                onPick={(selection) => {
                  setPicked(selection);
                  field.current?.focus();
                }}
                onReply={replyFromCanvas}
              />
            )
          }
        />
      ) : siteId ? (
        <SiteView site={siteId} onClose={() => closeSite(siteId)} />
      ) : (
        <Gallery
          read={galleryRead}
          onRetry={() => void refetch()}
          pieces={pieces}
          waiting={waiting}
          warning={read.data?.warning ?? false}
          now={now}
          onOpen={open}
          onEnded={onEnded}
          onTryAgain={tryAgain}
        />
      )}
      {!opened && !siteId && <YourLook kit={kit} onTeach={teach} disabled={offline || modelOff} />}
    </Page>
  );
}

function MakingLine({ text }: { text: string }) {
  return (
    <div className="flex min-h-12 items-center gap-3" role="status">
      <span className="flex-none">
        <Orb size={24} state="working" />
      </span>
      <p className="m-0 text-body text-ink">{text}</p>
    </div>
  );
}

function useChangeWatch(session: string | null): "none" | "working" | "ended" {
  const tasks = useTasks({ sessionId: session, running: !!session });
  const all = tasks.data?.tasks ?? [];
  const working = all.length > 0 && jobWorks(all);
  const [seen, setSeen] = useState<string | null>(null);
  if (session && working && seen !== session) setSeen(session);
  if (!session) return "none";
  return seen === session && !working && tasks.isFetched ? "ended" : "working";
}
