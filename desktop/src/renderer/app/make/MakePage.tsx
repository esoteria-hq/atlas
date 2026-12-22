// Make: the studio header, the ask box with prompt chips, clean two-tone paper covers, and a
// full-width focus reader when a piece is opened.
import { useStore } from "@nanostores/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import type { CanvasSelection } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { useModelOff } from "../../api/health";
import { imageQuery } from "../../api/image";
import { ALL_PUBLISHED_KEY, allPublishedQuery, chatOf, openFile } from "../../api/published-files";
import { useSkills } from "../../api/skills";
import { Orb } from "../../components/orb/Orb";
import { Page, Tabs } from "../../components/page";
import { useSaid } from "../../components/say";
import { every, nextFrame } from "../../lib/timers";
import { useNow } from "../../lib/use-now";
import { useConversationTarget } from "../../store/conversation";
import { useNavigator } from "../../store/nav";
import { useReach } from "../../store/reach";
import { PieceCanvas } from "../files/PieceCanvas";
import {
  jobWorks,
  startSession,
  useChatStores,
  useSessionsWaitingOnUser,
  useTasks,
} from "../session";
import { useScreenMeta } from "../shell/screen-meta";
import { areaLabel } from "../work";
import { Gallery, type GalleryRead } from "./Gallery";
import { buildLibraryItems } from "./library-items";
import { LibraryView } from "./LibraryView";
import {
  ANY,
  askOf,
  type AudioVoice,
  DEFAULT_AUDIO_VOICE,
  DEFAULT_RATIO,
  DEFAULT_VIDEO_DURATION,
  DEFAULT_VIDEO_RATIO,
  kindById,
  kindsFor,
  type MakeKind,
  makingWord,
  mediaKind,
  type Ratio,
  RATIOS,
  sentenceKind,
  TOOL_SKILL,
  type VideoDuration,
  type VideoRatio,
} from "./kinds";
import { forgetMade, type MadeHere, useMadeHere } from "./made-here";
import { MakeBox, referencesOf } from "./MakeBox";
import { MakeModelStrip } from "./MakeModelStrip";
import { aboutVersion, MAKE_PROMPTS, MAKE_WORDS, type MakePrompt, makingLine } from "./make-words";
import { type Piece, piecesFrom, waitingMakes } from "./pieces";
import { PieceView } from "./PieceView";
import { MAKE_READS, type MakeReads, useServedKinds } from "./served";
import { newestOf, SiteView, useSite } from "./sites";
import { sendToPiece, startPiece } from "./start-piece";

const CLICK_ONLY_WORDS = [MAKE_WORDS.remove, MAKE_WORDS.removeForGood, MAKE_WORDS.saveToDrive];
const CLICK_ONLY = /^(delete|remove|save (it )?to (my )?drive)\b/i;

export const MAKING_EVERY_MS = 3_000;

type MakeMode = "create" | "library";

const MAKE_VIEW_TABS: readonly { key: MakeMode; label: string }[] = [
  { key: "create", label: MAKE_WORDS.createTab },
  { key: "library", label: MAKE_WORDS.libraryTab },
];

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
  const [kind, setKind] = useState<MakeKind>(ANY);
  const [ratio, setRatio] = useState<Ratio>(DEFAULT_RATIO);
  const [videoRatio, setVideoRatio] = useState<VideoRatio>(DEFAULT_VIDEO_RATIO);
  const [videoDuration, setVideoDuration] = useState<VideoDuration>(DEFAULT_VIDEO_DURATION);
  const [audioVoice, setAudioVoice] = useState<AudioVoice>(DEFAULT_AUDIO_VOICE);
  const [words, setWords] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [again, setAgain] = useState<string | null>(null);
  const [revising, setRevising] = useState(false);
  const references = referencesOf(files, setFiles, refusal, setRefusal);
  const field = useRef<HTMLTextAreaElement>(null);

  const read = useQuery(allPublishedQuery(engine));
  const imageRead = useQuery(imageQuery(engine));
  const imageUnconfigured = imageRead.data !== undefined && imageRead.data.chosen === null;
  const madeWithout = imageRead.data?.draws || imageRead.data?.on_plan;
  const needsSetup = imageUnconfigured && !madeWithout ? new Set(["picture"]) : undefined;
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
  const nav = useStore(navigator.$nav);
  const requestedKind = nav.tab?.startsWith("kind:") ? nav.tab.slice(5) : null;
  const [appliedKindKey, setAppliedKindKey] = useState<string | null>(null);
  const kindKey = requestedKind ? `${nav.opened}:${requestedKind}` : null;
  if (kindKey && kindKey !== appliedKindKey) {
    setAppliedKindKey(kindKey);
    if (requestedKind) setKind(kindById(requestedKind, kinds));
  }
  const mode: MakeMode =
    nav.view?.mode === "library"
      ? "library"
      : nav.view?.mode === "create"
        ? "create"
        : nav.tab === "library"
          ? "library"
          : "create";
  const openId = nav.view?.piece || null;
  const siteId = nav.view?.site || (nav.tab?.startsWith("site:") ? nav.tab.slice(5) : null);
  const site = useSite(siteId);
  const libraryPieces =
    openId &&
    !pieces.some((piece) => piece.id === openId || piece.versions.some((v) => v.id === openId))
      ? buildLibraryItems({ files: published, madeHere, siteNames: [] }).flatMap((item) =>
          item.kind === "piece" ? [item.piece] : [],
        )
      : [];
  const opened = openId
    ? (pieces.find((piece) => piece.id === openId || piece.versions.some((v) => v.id === openId)) ??
      libraryPieces.find(
        (piece) => piece.id === openId || piece.versions.some((v) => v.id === openId),
      ) ??
      null)
    : null;
  const [selected, setSelected] = useState<string | null>(null);
  const shownId =
    opened && selected && opened.versions.some((one) => one.id === selected)
      ? selected
      : opened && openId && opened.versions.some((one) => one.id === openId)
        ? openId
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

  const reopened = nav.opened;
  useEffect(() => {
    if (opened || mode === "library") return;
    const active = document.activeElement;
    if (active && active !== document.body && active.tagName !== "MAIN" && active.closest("main"))
      return;
    field.current?.focus({ preventScroll: true });
  }, [reopened, opened, mode]);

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
      if (
        !startSession(chat, navigator, askOf(kind, words), {
          from: { area: "make", starter: null },
        })
      )
        return;
      setWords("");
      setKind(ANY);
      return;
    }
    const made = startPiece(
      { engine, queries, refreshChats: () => sessions.refresh() },
      {
        kind: mediaKind(kind, videoRatio, videoDuration, audioVoice),
        ratio: kind.id === "video" ? videoRatio : ratio,
        words,
        files: kind.id === "picture" ? files : [],
        ...(again ? { after: again } : {}),
      },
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
      { engine, queries, refreshChats: () => sessions.refresh() },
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

  const focusBoxEnd = () => {
    nextFrame(() => {
      const box = field.current;
      if (!box) return;
      box.focus();
      box.setSelectionRange(box.value.length, box.value.length);
    });
  };

  const applyPrompt = (prompt: MakePrompt) => {
    setKind(kindById(prompt.kind, kinds));
    setWords(prompt.words);
    focusBoxEnd();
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

  const toggleRevise = (next?: boolean) => {
    const target = next ?? !revising;
    setRevising(target);
    if (target) nextFrame(() => field.current?.focus());
  };

  const setMode = (next: MakeMode) => {
    navigator.replace("make", next === "library" ? { tab: "library" } : undefined);
  };

  const openApp = (siteName: string) => {
    navigator.remember({ site: siteName });
  };

  const open = (piece: Piece) => {
    scrollAt.current = document.querySelector("main")?.scrollTop ?? 0;
    setSelected(null);
    setRevising(false);
    navigator.remember({ piece: piece.id });
  };

  const close = (focusId?: string | null) => {
    const targetId = focusId === undefined ? (opened?.id ?? openId) : focusId;
    navigator.remember({ piece: "" });
    setSelected(null);
    setChanging(null);
    setPicked(null);
    setRevising(false);
    nextFrame(() => {
      const main = document.querySelector("main");
      const tile = targetId
        ? document.querySelector<HTMLElement>(`[data-piece="${CSS.escape(targetId)}"]`)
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
    const at = pieces.findIndex((piece) => piece.id === (opened?.id ?? openId));
    const next = pieces[at + 1] ?? pieces[at - 1];
    close(next?.id ?? null);
  };

  const newest = making[0];
  const disabled = offline || modelOff;

  if (opened && shownId) {
    return (
      <Page
        ownTitle
        measure="wide"
        className="max-w-[1360px] gap-3 px-6 pt-2 pb-6 max-[760px]:px-3"
      >
        <PieceView
          piece={opened}
          selected={shownId}
          onSelect={setSelected}
          changing={!!changing}
          revising={revising}
          onToggleRevise={toggleRevise}
          onClose={() => close()}
          onDeleted={deleted}
          reviseBox={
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
              disabled={disabled}
              changing
              fieldRef={field}
              picked={picked}
              onUnpick={() => setPicked(null)}
            />
          }
          canvas={
            shownFile && (
              <PieceCanvas
                file={openFile(shownFile)}
                onPick={(selection) => {
                  setPicked(selection);
                  toggleRevise(true);
                }}
                onReply={replyFromCanvas}
              />
            )
          }
        />
      </Page>
    );
  }

  return (
    <Page
      measure="wide"
      head={
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex min-w-0 flex-col gap-1">
            <h1
              tabIndex={-1}
              className="m-0 font-display text-page [overflow-wrap:anywhere] outline-none max-[760px]:text-page-narrow"
            >
              {make}
            </h1>
            {!siteId && (
              <p className="m-0 text-body text-ink-3">
                {mode === "library"
                  ? MAKE_WORDS.librarySubtitle
                  : toolOffered
                    ? MAKE_WORDS.subtitleWithTool
                    : MAKE_WORDS.subtitle}
              </p>
            )}
          </div>
          {!siteId && (
            <Tabs
              tabs={MAKE_VIEW_TABS}
              current={mode}
              onPick={setMode}
              label={MAKE_WORDS.viewLabel}
            />
          )}
        </div>
      }
      line={newest ? <MakingLine text={makingLine(makingWord(newest.kind))} /> : undefined}
    >
      {siteId ? (
        <>
          <div className="flex flex-col gap-2.5">
            <MakeBox
              kinds={kinds}
              kind={kind}
              onKind={setKind}
              ratio={ratio}
              onRatio={setRatio}
              videoRatio={videoRatio}
              onVideoRatio={setVideoRatio}
              videoDuration={videoDuration}
              onVideoDuration={setVideoDuration}
              audioVoice={audioVoice}
              onAudioVoice={setAudioVoice}
              words={words}
              onWords={setWords}
              references={references}
              onSubmit={start}
              disabled={disabled}
              changing={!!site}
              holds={site?.name ?? null}
              fieldRef={field}
              picked={picked}
              onUnpick={() => setPicked(null)}
              {...(needsSetup ? { needsSetup } : {})}
            />
          </div>
          <SiteView site={siteId} onClose={() => closeSite(siteId)} />
        </>
      ) : mode === "library" ? (
        <LibraryView
          read={galleryRead}
          onRetry={() => void refetch()}
          files={published}
          madeHere={madeHere}
          now={now}
          onOpenPiece={open}
          onOpenApp={openApp}
        />
      ) : (
        <>
          <div className="flex flex-col gap-2.5">
            <MakeBox
              kinds={kinds}
              kind={kind}
              onKind={setKind}
              ratio={ratio}
              onRatio={setRatio}
              videoRatio={videoRatio}
              onVideoRatio={setVideoRatio}
              videoDuration={videoDuration}
              onVideoDuration={setVideoDuration}
              audioVoice={audioVoice}
              onAudioVoice={setAudioVoice}
              words={words}
              onWords={setWords}
              references={references}
              onSubmit={start}
              disabled={disabled}
              changing={false}
              holds={null}
              fieldRef={field}
              picked={picked}
              onUnpick={() => setPicked(null)}
              {...(needsSetup ? { needsSetup } : {})}
            />
            {!disabled && kind.id === "picture" && imageUnconfigured && imageRead.data && (
              <MakeModelStrip image={imageRead.data} kind={kind.id} />
            )}
            {!disabled && (
              <div className="flex flex-wrap items-center gap-1.5" data-make-prompts="">
                {MAKE_PROMPTS.map((prompt) => (
                  <button
                    key={prompt.label}
                    type="button"
                    data-raw="chip"
                    onClick={() => applyPrompt(prompt)}
                    className="inline-flex h-7 items-center rounded-full bg-paper px-3 text-faint font-medium text-ink-2 transition-colors duration-150 hover:bg-paper-3 hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
                  >
                    {prompt.label}
                  </button>
                ))}
              </div>
            )}
          </div>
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
        </>
      )}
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
