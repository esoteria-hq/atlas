// Make: where a piece starts. Things to ask for stand along the lane as what they would be, then
// what is being made and the newest pieces, whose own shelf is the Library; the box that asks is at
// the foot. A piece opens here, in the page's place.
import { useStore } from "@nanostores/react";
import { type QueryClient, useQuery, useQueryClient } from "@tanstack/react-query";
import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import type { CanvasSelection } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { useModelOff } from "../../api/health";
import { imageQuery } from "../../api/image";
import { ALL_PUBLISHED_KEY, allPublishedQuery, chatOf, openFile } from "../../api/published-files";
import { useRepZone } from "../../api/settings";
import { useSkills } from "../../api/skills";
import { Icon } from "../../components/icon";
import { Page } from "../../components/page";
import { useSaid } from "../../components/say";
import { Button } from "../../components/ui/button";
import { useRovingList } from "../../components/use-roving-list";
import { Walk, WalkGroup } from "../../components/walk";
import { every, nextFrame } from "../../lib/timers";
import { dayKeyIn } from "../../lib/time";
import { useNow } from "../../lib/use-now";
import { cn } from "../../lib/utils";
import { waitWords } from "../../lib/wait-words";
import { useConversationTarget } from "../../store/conversation";
import { useNavigator } from "../../store/nav";
import { useReach } from "../../store/reach";
import { PieceCanvas } from "../files/PieceCanvas";
import {
  jobWaitsOnUser,
  startSession,
  useChatStores,
  useSessionsWaitingOnUser,
  useTasks,
} from "../session";
import { type Crumb, useScreenMeta } from "../shell/screen-meta";
import { areaLabel } from "../work";
import { changeLanded, editAside, giveBack, isOn, leftOf, NOTHING_SAID, useAsides } from "./asides";
import { begun, FollowChange } from "./change-piece";
import { type GalleryRead, Recent } from "./Recent";
import { RATIOS, shapeOf, Shelf, ShelfRows } from "./shelf";
import { blankOf, StartCard } from "./StartCard";
import {
  ANY,
  askOf,
  type AudioVoice,
  DEFAULT_AUDIO_VOICE,
  DEFAULT_SHAPE,
  DEFAULT_VIDEO_DURATION,
  DEFAULT_VIDEO_RATIO,
  kindById,
  kindsFor,
  type MakeKind,
  mediaKind,
  type Shape,
  SHAPES,
  sentenceKind,
  takesShape,
  TOOL_SKILL,
  type VideoDuration,
  type VideoRatio,
} from "./kinds";
import { forgetMade, type MadeHere, markFailed, makeAgain, useMadeHere } from "./made-here";
import { MakeBox, referencesOf } from "./MakeBox";
import { type Maker, makersOf } from "./makers";
import { MakeModelStrip } from "./MakeModelStrip";
import {
  aboutVersion,
  changingLine,
  MAKE_PROMPTS,
  MAKE_WORDS,
  type MakePrompt,
} from "./make-words";
import { type Piece, pieceHolding, piecesFrom, waitingMakes } from "./pieces";
import { isRead, PieceView } from "./PieceView";
import { PictureToChange } from "./PictureToChange";
import { MAKE_READS, type MakeReads, useServedKinds } from "./served";
import { newestOf, SiteLine, SiteView, useSite } from "./sites";
import { sendToPiece, startPiece } from "./start-piece";

const CLICK_ONLY_WORDS = [MAKE_WORDS.remove, MAKE_WORDS.removeForGood, MAKE_WORDS.saveToDrive];
const CLICK_ONLY = /^(delete|remove|save (it )?to (my )?drive)\b/i;

export const MAKING_EVERY_MS = 3_000;

/** The way back out of Make: Work, where it was picked there, else the Library, which keeps what is
 * made. */
const cameFrom = (section: string | undefined): Crumb =>
  section === "work" ? ["Work", ["work"]] : ["Library", ["library"]];

/** What was typed and chosen when the user last left Make, back in the box when they return. */
interface Draft {
  readonly kind: MakeKind;
  readonly ratio: Shape;
  readonly maker: Maker;
  readonly words: string;
  readonly files: File[];
}
const drafts = new WeakMap<QueryClient, Draft>();

export function MakePage({ reads = MAKE_READS }: { reads?: MakeReads } = {}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const { chat, sessions } = useChatStores();
  const offline = useStore(useReach().$reach) === "offline";
  const modelOff = useModelOff();
  const now = useNow(60_000);
  const zone = useRepZone();
  const toolOffered = (useSkills().data ?? []).some(
    (skill) => skill.name === TOOL_SKILL && skill.enabled === true && skill.problem === null,
  );
  const kinds = kindsFor(useServedKinds(reads.makeKinds), true, toolOffered);
  const [left] = useState(() => drafts.get(queries));
  const [kind, setKind] = useState<MakeKind>(left?.kind ?? ANY);
  const [ratio, setRatio] = useState<Shape>(left?.ratio ?? DEFAULT_SHAPE);
  const [pickedMaker, setMaker] = useState<Maker>(left?.maker ?? "auto");
  const [videoRatio, setVideoRatio] = useState<VideoRatio>(DEFAULT_VIDEO_RATIO);
  const [videoDuration, setVideoDuration] = useState<VideoDuration>(DEFAULT_VIDEO_DURATION);
  const [audioVoice, setAudioVoice] = useState<AudioVoice>(DEFAULT_AUDIO_VOICE);
  const [words, setWords] = useState(left?.words ?? "");
  // What is said of an opened piece stays with that piece: apart from the next thing to make, and
  // still there when it is opened again.
  const asides = useAsides();
  const [files, setFiles] = useState<File[]>(left?.files ?? []);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [again, setAgain] = useState<string | null>(null);
  const references = referencesOf(files, setFiles, refusal, setRefusal);
  const field = useRef<HTMLTextAreaElement>(null);
  const [hint, setHint] = useState<string | null>(null);
  const {
    ref: laneRef,
    onKeyDown: walkLane,
    onFocus: onLaneFocus,
  } = useRovingList<HTMLDivElement>({ columns: true });
  const onLaneKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const was = document.activeElement;
    walkLane(event);
    // Down from the lowest row is the box.
    if (event.key === "ArrowDown" && document.activeElement === was) field.current?.focus();
  };

  const read = useQuery(allPublishedQuery(engine));
  const imageRead = useQuery(imageQuery(engine));
  const imageUnconfigured = imageRead.data !== undefined && imageRead.data.chosen === null;
  const makers = makersOf(imageRead.data);
  const maker = makers.some((one) => one.id === pickedMaker) ? pickedMaker : "auto";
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
  const openId = nav.view?.piece || null;
  // An app the Library opened is named by the tab until it is closed, which the view says.
  const tabSite = nav.tab?.startsWith("site:") ? nav.tab.slice(5) : null;
  const siteId = (nav.view?.site ?? tabSite) || null;
  const fromLibrary = nav.history.at(-1)?.section === "library";
  const site = useSite(siteId);
  const opened = openId
    ? (pieces.find((piece) => piece.id === openId || piece.versions.some((v) => v.id === openId)) ??
      pieceHolding(published, openId))
    : null;
  const [selected, setSelected] = useState<string | null>(null);
  const shownId =
    opened && selected && opened.versions.some((one) => one.id === selected)
      ? selected
      : // A piece can go by its first version's id: opened as the piece, it shows its newest.
        opened && openId && openId !== opened.id && opened.versions.some((v) => v.id === openId)
        ? openId
        : (opened?.versions[0]?.id ?? null);
  const shownFile = opened?.versions.find((one) => one.id === shownId) ?? null;
  const make = areaLabel("make");
  const openFace = opened?.versions[0];
  // Named for where Back goes: what the Library opened is still the Library's.
  const inLibrary = nav.view?.under === "library";
  const under = inLibrary ? "Library" : make;
  useScreenMeta(
    openFace
      ? { crumbs: [[under], [openFace.name]], back: () => close() }
      : siteId
        ? { crumbs: [[under], [siteId]], back: () => closeSite(siteId) }
        : { crumbs: [cameFrom(nav.history.at(-1)?.section), [make]] },
  );
  const [picked, setPicked] = useState<CanvasSelection | null>(null);
  const subject = opened?.id ?? `site:${siteId}`;
  const aside = asides[subject] ?? NOTHING_SAID;
  const changeWords = aside.words;
  const setChangeWords = (next: string) =>
    editAside(queries, subject, () => ({ words: next, notChanged: null }));
  // What is pinned on another version waits there until that version is shown.
  const comments = aside.comments.filter(isOn(shownId));
  const writing = aside.writing?.file === shownId ? aside.writing : null;
  // A change goes on when its piece is closed: its version shows on the tile, or on opening it.
  const changes = Object.values(asides).flatMap((one) => (one.changing ? [one.changing] : []));
  const underWay = opened ? aside.changing : null;
  const came = !!underWay && (opened?.versions.length ?? 0) > underWay.count;
  const changingHere = came ? null : underWay;
  const [landed, setLanded] = useState<string | null>(null);
  if (came && landed !== underWay.id) {
    setLanded(underWay.id);
    setSelected(opened?.versions[0]?.id ?? null);
  }
  const jobs = useTasks({
    sessionId: openFace ? chatOf(openFace) : null,
    running: !!changingHere,
  }).data;
  const asks = changingHere?.landedAt ? jobWaitsOnUser(jobs?.tasks ?? []) : null;
  const scrollAt = useRef(0);
  const galleryRead: GalleryRead = read.isError ? "failed" : read.isPending ? "loading" : "ready";

  const { refetch } = read;
  // Each picture says whether the image model's account could pay for it.
  const { refetch: refetchImage } = imageRead;
  const modelPicked = !imageUnconfigured;
  const reading = making.length > 0 || changes.length > 0;
  useEffect(() => {
    if (!reading) return;
    return every(MAKING_EVERY_MS, () => {
      if (document.visibilityState !== "visible") return;
      void refetch();
      if (modelPicked) void refetchImage();
    });
  }, [reading, refetch, modelPicked, refetchImage]);

  const draft = { kind, ratio, maker, words, files };
  const leaving = useRef(draft);
  useEffect(() => {
    leaving.current = draft;
  });
  useEffect(
    () => () => {
      drafts.set(queries, leaving.current);
    },
    [queries],
  );

  const onEnded = async (id: string) => {
    await Promise.all([
      queries.refetchQueries({ queryKey: ALL_PUBLISHED_KEY }),
      modelPicked && refetchImage(),
    ]);
    setEnded((was) => new Set([...was, id]));
  };

  const changeSite = (text: string): boolean => {
    const job = site ? newestOf(site) : null;
    if (!job || !sendToPiece({ engine }, job.session_id, text.trim(), { failed: () => undefined }))
      return false;
    setChangeWords("");
    return true;
  };

  /** Sends what was said of the opened piece with every comment pinned on it. */
  const change = (said: string, about = true): boolean => {
    const face = opened?.versions[0];
    const shown = opened?.versions.find((one) => one.id === shownId) ?? face;
    if (!opened || !face || !shown) return false;
    const typed = said.trim();
    // A comment still being written goes with the rest: it was said too.
    const pinned = [...comments, ...leftOf(writing)];
    const notes = pinned.map((comment) => `${comment.targetLabel}: ${comment.note}`);
    const all = [...notes, ...(typed ? [typed] : [])].join("\n");
    const oneName = opened.versions.every((version) => version.name === face.name);
    const number = oneName ? opened.versions.length - opened.versions.indexOf(shown) : undefined;
    const text = about && shown.id !== face.id ? aboutVersion(shown.name, all, number) : all;
    const asking = begun({
      id: crypto.randomUUID(),
      session: chatOf(face),
      piece: opened.id,
      count: opened.versions.length,
      earlier: new Set((jobs?.tasks ?? []).flatMap((job) => (job.parent_id ? [] : [job.id]))),
      line: changingLine(pinned.map((comment) => comment.targetLabel)),
      words: typed,
      comments: pinned,
    });
    const on = {
      landed: () => changeLanded(queries, asking),
      failed: (why: string) => giveBack(queries, asking, why),
    };
    const sent = sendToPiece({ engine }, asking.session, text, on, {
      selection: picked,
      comments: pinned.map((comment) => comment.payload),
    });
    if (!sent) return false;
    setPicked(null);
    editAside(queries, opened.id, (was) => ({
      comments: was.comments.filter((comment) => !comments.includes(comment)),
      writing: writing ? null : was.writing,
      notChanged: null,
      changing: asking,
    }));
    return true;
  };

  const changeOpened = () => {
    if (change(changeWords)) setChangeWords("");
  };

  /** Starts a piece from the box's kind, shape and pictures; false when nothing was sent. */
  const makePiece = (what: MakeKind, asked: string): boolean => {
    const made = startPiece(
      { engine, queries, refreshChats: () => sessions.refresh() },
      {
        kind: mediaKind(what, videoRatio, videoDuration, audioVoice),
        ratio:
          what.id === "video"
            ? videoRatio
            : takesShape(what, asked, files.length)
              ? ratio
              : DEFAULT_SHAPE,
        maker: takesShape(what, asked, files.length) ? maker : "auto",
        words: asked,
        files: what.id === "picture" || what.id === "any" ? files : [],
        ...(again ? { after: again } : {}),
      },
    );
    if (!made) return false;
    // The next thing made is another thing: its shape is asked for afresh.
    setRatio(DEFAULT_SHAPE);
    references.clear();
    return true;
  };

  const start = () => {
    if (opened) return changeOpened();
    if (site) return changeSite(changeWords);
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
    if (makePiece(kind, words)) setWords("");
  };

  useConversationTarget("page", (said) => {
    if (CLICK_ONLY.test(said.trim())) return { refused: MAKE_WORDS.needsAClick };
    if (offline || modelOff) return false;
    if (site) return changeSite(said) ? { acted: MAKE_WORDS.changing } : false;
    if (opened) return change(said) ? { acted: MAKE_WORDS.changing } : false;
    // Said aloud is typed: what the box holds beside the words goes with them.
    if (!makePiece(sentenceKind(kind) ? ANY : kind, said)) return false;
    return { acted: MAKE_WORDS.making };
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
            run: () => document.querySelector<HTMLButtonElement>("[data-download]")?.click(),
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

  const tryAgain = (made: MadeHere, past?: string) => {
    // Its chat holds the words and the pictures sent with them: ask it again there, in one press.
    const asked = askOf(kindById(made.kind, kinds), made.words, made.ratio, made.maker);
    const failed = (why: string) => markFailed(queries, made.id, why);
    if (made.session && sendToPiece({ engine }, made.session, asked, { failed })) {
      makeAgain(queries, made.id, past);
      setEnded((was) => new Set([...was].filter((id) => id !== made.id)));
      return;
    }
    setAgain(made.id);
    setKind(kindById(made.kind, kinds));
    setRatio(SHAPES.find((one) => one === made.ratio) ?? DEFAULT_SHAPE);
    setWords(made.words);
    field.current?.focus();
  };

  const open = (piece: Piece) => {
    scrollAt.current = document.querySelector("main")?.scrollTop ?? 0;
    setSelected(null);
    navigator.remember({ piece: piece.id });
  };

  const close = (focusId?: string | null) => {
    const targetId = focusId === undefined ? (opened?.id ?? openId) : focusId;
    // Closed, it goes back to where it was opened from.
    if (nav.view?.from === "library" && fromLibrary) return navigator.back("make");
    navigator.remember({ piece: "" });
    setSelected(null);
    if (!leftOf(aside.writing).length) editAside(queries, subject, () => ({ writing: null }));
    setPicked(null);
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
    if (tabSite === name && fromLibrary) return navigator.back("make");
    navigator.remember({ site: "" });
    nextFrame(() =>
      document
        .querySelector<HTMLElement>(`[data-site="${CSS.escape(name)}"]`)
        ?.focus({ preventScroll: true }),
    );
  };

  const deleted = () => {
    // Nothing is left of it to wait for or make again.
    if (opened?.made) forgetMade(queries, new Set([opened.made.id]));
    const at = pieces.findIndex((piece) => piece.id === (opened?.id ?? openId));
    const next = pieces[at + 1] ?? pieces[at - 1];
    close(next?.id ?? null);
  };

  const disabled = offline || modelOff;
  const versionsNow = async (id: string) => {
    const { data } = await refetch({ throwOnError: true });
    const all = piecesFrom(data?.files ?? [], madeHere);
    return all.find((piece) => piece.id === id)?.versions.length ?? 0;
  };
  const followed = changes.map((change) => (
    <FollowChange key={change.id} change={change} versionsNow={versionsNow} />
  ));

  if (opened && shownId) {
    const hasWords = opened.kind === "picture" && !!changeWords.trim();
    const changeBox = (
      <MakeBox
        kinds={kinds}
        kind={kind}
        onKind={setKind}
        ratio={ratio}
        onRatio={setRatio}
        words={changeWords}
        onWords={setChangeWords}
        references={references}
        onSubmit={start}
        disabled={disabled}
        changing
        fieldRef={field}
        picked={picked}
        onUnpick={() => setPicked(null)}
      />
    );
    return (
      <Page
        ownTitle
        measure="wide"
        className={cn(
          "min-h-full",
          !(shownFile && isRead(opened, shownFile)) && "max-w-[1360px] px-6 max-[760px]:px-3",
        )}
      >
        {followed}
        <PieceView
          piece={opened}
          selected={shownId}
          onSelect={setSelected}
          changing={!!changingHere}
          pending={comments.length > 0 || !!writing || hasWords}
          onClose={() => close()}
          onDeleted={deleted}
          sameDay={pieces.filter(
            (one) => one.id !== opened.id && dayKeyIn(one.at, zone) === dayKeyIn(opened.at, zone),
          )}
          onOpenPiece={open}
          changeBox={changeBox}
          canvas={
            shownFile && opened.kind === "canvas" ? (
              <PieceCanvas
                file={openFile(shownFile)}
                onPick={(selection) => {
                  setPicked(selection);
                  nextFrame(() => field.current?.focus());
                }}
                onReply={(text) => change(text, false)}
              />
            ) : null
          }
          picture={
            shownFile && opened.kind === "picture" ? (
              <PictureToChange
                file={shownFile}
                comments={comments}
                writing={writing}
                onWriting={(next) =>
                  editAside(queries, subject, (was) => ({
                    writing: next,
                    // One left half written on another version waits there, queued.
                    comments:
                      was.writing && was.writing.file !== shownFile.id
                        ? [...was.comments, ...leftOf(was.writing)]
                        : was.comments,
                  }))
                }
                onComment={(comment) =>
                  editAside(queries, subject, (was) => ({
                    comments: [...was.comments, comment],
                    notChanged: null,
                  }))
                }
                onRemove={(gone) =>
                  editAside(queries, subject, (was) => ({
                    comments: was.comments.filter((comment) => !gone.has(comment.id)),
                  }))
                }
                onApply={changeOpened}
                changing={changingHere}
                asks={asks && waitWords(asks.wait_reason)}
                notChanged={aside.notChanged}
                quiet={!!writing || hasWords}
                onOpenChat={() => navigator.go("session", { id: chatOf(shownFile) })}
                onTakeOut={(line) => {
                  const ask = MAKE_WORDS.takeOut(line);
                  // Said beside whatever is typed already, so several can go in one change.
                  const typed = changeWords.trim();
                  const ended = !typed || /[.!?”]$/.test(typed) ? typed : `${typed}.`;
                  if (!typed.includes(ask)) setChangeWords([ended, ask].filter(Boolean).join(" "));
                  focusBoxEnd();
                }}
                box={changeBox}
              />
            ) : null
          }
        />
      </Page>
    );
  }

  const box = (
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
      references={references}
      onSubmit={start}
      disabled={disabled}
      fieldRef={field}
      picked={picked}
      onUnpick={() => setPicked(null)}
      {...(needsSetup ? { needsSetup } : {})}
      {...(siteId
        ? {
            words: changeWords,
            onWords: setChangeWords,
            changing: !!site,
            holds: site?.name ?? null,
          }
        : {
            words,
            onWords: setWords,
            changing: false,
            holds: null,
            makers,
            maker,
            onMaker: setMaker,
            hint,
          })}
    />
  );

  if (siteId)
    return (
      <Page measure="walk" title={siteId} about={site && <SiteLine project={site} />}>
        {followed}
        <SiteView site={siteId} onClose={() => closeSite(siteId)} />
        <div data-make-dock="">{box}</div>
      </Page>
    );

  return (
    <Page
      measure="walk"
      title={make}
      about={
        <span className="sr-only">
          {toolOffered ? MAKE_WORDS.subtitleWithTool : MAKE_WORDS.subtitle}
        </span>
      }
      right={
        <Button variant="quiet" size="sm" onClick={() => navigator.go("library")}>
          <Icon name="layers" size="xs" />
          {MAKE_WORDS.library}
        </Button>
      }
    >
      {followed}
      <Walk label={MAKE_WORDS.galleryLabel} className="min-h-[220px]">
        <div ref={laneRef} onKeyDown={onLaneKey} onFocus={onLaneFocus} className="contents">
          <Shelf>
            {(rows) => (
              <>
                {!disabled && (
                  <WalkGroup name={MAKE_WORDS.startFrom} className="shelf-rows">
                    <ShelfRows
                      items={MAKE_PROMPTS}
                      rows={rows}
                      ratioOf={(prompt) => RATIOS[shapeOf(blankOf(prompt))]}
                    >
                      {(prompt) => (
                        <StartCard
                          key={prompt.label}
                          prompt={prompt}
                          onStart={() => applyPrompt(prompt)}
                          onHint={setHint}
                        />
                      )}
                    </ShelfRows>
                  </WalkGroup>
                )}
                <Recent
                  read={galleryRead}
                  rows={rows}
                  onRetry={() => void refetch()}
                  pieces={pieces}
                  waiting={waiting}
                  now={now}
                  onOpen={open}
                  onEnded={onEnded}
                  onTryAgain={tryAgain}
                  onDismiss={(made) => forgetMade(queries, new Set([made.id]))}
                />
              </>
            )}
          </Shelf>
        </div>
      </Walk>
      <div data-make-dock="" className="flex flex-col gap-2">
        {read.data?.warning && (
          <p className="m-0 flex flex-wrap items-center gap-2 px-1 text-meta text-ink">
            {MAKE_WORDS.spaceNearlyFull}
            <Button
              variant="ghost"
              size="sm"
              onClick={() => navigator.go("library", { tab: "largest" })}
            >
              {MAKE_WORDS.manage}
            </Button>
          </p>
        )}
        {!disabled && kind.id === "picture" && imageRead.data && (
          <MakeModelStrip image={imageRead.data} maker={maker} />
        )}
        {box}
      </div>
    </Page>
  );
}
