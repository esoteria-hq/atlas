// The Work page, opened by the rail's Work row: every business area on one page. Top to bottom: the
// title, what Work is and, once counted, what needs the user and what Atlas did across the areas;
// one ask box; one `Needs you` across the areas, each row naming its area and opening its thing on
// Needs you; then a card per area: what it does, what needs the user there, what Atlas is on, its
// first three starts, its connected apps and its key to the area's page. Every number is the area
// page's own (`useAreas`), and the starts are in `Start something`'s order. Nothing here wears the
// dot light: no need opens in place. States as an area page's: only a failed read of what needs the
// user errors the page, the first run asks for email, out of reach the box and the starts wait.
import { useStore } from "@nanostores/react";
import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useRef, useState } from "react";
import { useChatExtras } from "../../api/chat-extras";
import { appendMarkupPrompt } from "../../lib/image-markup";
import { type Connector, connectorId } from "../../api/connectors";
import { useEngine } from "../../api/engine-context";
import { useModelOff } from "../../api/health";
import { type Need, needWords, useNeeds } from "../../api/needs";
import { allPublishedQuery } from "../../api/published-files";
import { AskFrame, AskSend } from "../../components/ask-frame";
import { Icon } from "../../components/icon";
import { Page, ReadFailed, SectionLabel, Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { PromptField } from "../../components/ui/prompt-field";
import { useRovingList } from "../../components/use-roving-list";
import { DictateKey, handleDictateKeyDown, useInlineDictate } from "../../components/voice-keys";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useKeysWait, useReachNow } from "../../store/reach";
import type { ApprovalCard } from "../../../contract/generated";
import { CardStatePill } from "../../components/card-frame";
import { useCardState } from "../approvals";
import { iconOf, logoOf } from "../connectors";
import { ConnectMail, HomeRow, HomeRows, HomeSection, useConnectFirstRun } from "../home";
import { needIcon } from "../needs/NeedsList";
import { KIND_MARK, MAKE_PROMPTS, piecesFrom } from "../make";
import {
  AttachKey,
  FileChips,
  FileDrop,
  startSession,
  startSessionWithFiles,
  useChatStores,
  useMessageFiles,
} from "../session";
import { useScreenMeta } from "../shell/screen-meta";
import { type Area, areaById, BUSINESS, type ListedStarter, starterMark } from "./areas";
import { useStartHere } from "./AreaBox";
import { RunningBar, runningTitle, useWorking } from "./board/RunningBar";
import { useStartStarter } from "./start";
import { useStartOrder } from "./use-start-order";
import { type AreaView, useAreas } from "./use-area";
import {
  allOf,
  AREA_SUBTITLE,
  areaStatus,
  BOX_OFFLINE,
  FIRST_RUN,
  inArea,
  makePieces,
  openArea,
  SECTION,
  START,
  WORK,
  workStatus,
} from "./work-words";

/** The most rows the page's `Needs you` draws before `All N`. */
const MOST_NEEDS = 5;
/** The starts on an area's card. */
const MOST_STARTS = 3;

const IDS = BUSINESS.map((area) => area.id);

export function WorkOverview() {
  useScreenMeta({ crumbs: [[WORK.title]] });
  const needsRead = useNeeds();
  const { views, counted } = useAreas(IDS);
  const firstRun = useConnectFirstRun();
  const offline = useReachNow() === "offline";
  const modelOff = useModelOff();
  const keysWait = useKeysWait();
  const disabled = offline || modelOff;

  if (needsRead.failed)
    return (
      <Page title={WORK.title} measure="wide">
        <ReadFailed what={WORK.failed} busy={needsRead.busy} onRetry={needsRead.retry} />
      </Page>
    );
  // Each area's needs, in Needs you's own order.
  const at = new Map(needsRead.items.map((need, i) => [need.key, i]));
  const waiting = BUSINESS.flatMap((area, i) =>
    (views[i]?.needs ?? []).map((need) => ({ area, need })),
  ).sort((a, b) => (at.get(a.need.key) ?? 0) - (at.get(b.need.key) ?? 0));
  const did = views.reduce((sum, view) => sum + view.actsThisWeek, 0);
  const status = counted ? workStatus(waiting.length, did) : null;
  return (
    <Page measure="wide" className="gap-6" title={WORK.title} about={status ?? WORK.about}>
      <WorkBox disabled={disabled} />
      {firstRun && (
        <div
          data-first-run=""
          className="flex flex-wrap items-center justify-between gap-3 rounded-paper bg-paper-2 px-4 py-3 shadow-(--shadow-line)"
        >
          <p className="m-0 text-body text-ink-2">{FIRST_RUN}</p>
          <ConnectMail />
        </div>
      )}
      {!needsRead.bothListsRead ? (
        <Skeleton rows={3} height={54} />
      ) : (
        waiting.length > 0 && <NeedsAcross waiting={waiting} />
      )}
      <section aria-labelledby="work-areas" className="@container flex flex-col gap-3">
        <SectionLabel id="work-areas">{WORK.areas}</SectionLabel>
        <div className="grid grid-cols-1 gap-3 @[720px]:grid-cols-2">
          {BUSINESS.map((area, i) => {
            const view = views[i];
            return view ? (
              <AreaCard
                key={area.id}
                area={area}
                view={view}
                counted={counted}
                waits={disabled || keysWait}
              />
            ) : null;
          })}
        </div>
      </section>
      <MakeStudioSection waits={disabled || keysWait} />
    </Page>
  );
}

/** The page's one ask box: the words start a chat about any area, matching Home's ask bar. */
function WorkBox({ disabled }: { disabled: boolean }) {
  const { chat, unsent } = useChatStores();
  const navigator = useNavigator();
  const field = useRef<HTMLTextAreaElement | null>(null);
  const [words, setWords] = useState("");
  const takesFiles = useChatExtras().messageFiles;
  const files = useMessageFiles(unsent, "work");
  const [busy, setBusy] = useState(false);
  const dictate = useInlineDictate({
    text: words,
    setText: setWords,
    disabled: disabled || busy,
    fieldRef: field,
  });
  const ready =
    !disabled &&
    (words.trim().length > 0 || dictate.listening || (takesFiles && files.files.length > 0));
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!ready || busy) return;
    const spoken = dictate.listening ? ((await dictate.stop()) ?? "") : words;
    const going = takesFiles ? files.files : [];
    if (!spoken.trim() && going.length === 0) return;
    if (going.length === 0) {
      if (startSession(chat, navigator, spoken.trim())) setWords("");
      return;
    }
    setBusy(true);
    const went = await startSessionWithFiles(chat, navigator, spoken.trim(), going);
    setBusy(false);
    if (went.kind === "kept") {
      if (went.why) files.keep(went.why);
      return;
    }
    files.clear();
    if (went.kind === "started") setWords("");
  };
  const placeholder = disabled ? BOX_OFFLINE : WORK.box;
  return (
    <AskFrame
      onSubmit={(event) => void submit(event)}
      above={
        takesFiles && (
          <FileChips
            files={files}
            onAppendText={(prompt) => setWords(appendMarkupPrompt(words, prompt))}
          />
        )
      }
      attach={takesFiles && <AttachKey onFiles={files.add} disabled={disabled || busy} />}
    >
      {takesFiles && !disabled && (
        <FileDrop onFiles={files.add} onDropped={() => field.current?.focus()} />
      )}
      <PromptField
        ref={field}
        aria-label={WORK.boxName}
        data-search-field=""
        placeholder={
          dictate.listening ? (dictate.warming ? "Warming up speech…" : "Listening…") : placeholder
        }
        disabled={disabled}
        dir="auto"
        value={words}
        onChange={(event) => setWords(event.target.value)}
        onKeyDown={(event) => {
          handleDictateKeyDown(event, dictate);
        }}
        onPaste={takesFiles && !disabled ? files.onPaste : undefined}
        className="flex-1 self-center py-2 text-base leading-6"
      />
      {!disabled && (
        <span className="flex h-10 flex-none items-center empty:hidden">
          <DictateKey controller={dictate} disabled={busy} />
        </span>
      )}
      <AskSend ready={ready} label={START} rest={false} busy={busy} />
    </AskFrame>
  );
}

/** What became of a card that isn't simply waiting: "Didn't send". */
function CardState({ card }: { card: ApprovalCard }) {
  const state = useCardState(card);
  return state && <CardStatePill state={state} />;
}

/** `Needs you` across the areas: a row each, naming its area, opening its thing on Needs you. */
function NeedsAcross({ waiting }: { waiting: readonly { area: Area; need: Need }[] }) {
  const navigator = useNavigator();
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLDivElement>({ fromRest: true });
  const shown = waiting.slice(0, MOST_NEEDS);
  const open = (need: Need) =>
    need.from === "approval"
      ? navigator.go("approvals", { tab: need.part.card.id })
      : navigator.go("approvals", { id: need.work.id });
  return (
    <div ref={ref} onKeyDown={onKeyDown} onFocus={onFocus}>
      <HomeSection
        label={SECTION.needs}
        count={waiting.length}
        more={
          waiting.length > shown.length
            ? { label: allOf(waiting.length), go: () => navigator.go("approvals") }
            : undefined
        }
      >
        <HomeRows>
          {shown.map(({ area, need }) => {
            const { title, line } = needWords(need);
            const stopped = need.when === "now";
            const said = inArea(area, line);
            const card = need.from === "approval" ? need.part.card : null;
            return (
              <HomeRow
                key={need.key}
                icon={needIcon(need)}
                end={card && <CardState card={card} />}
                title={title}
                line={said}
                label={title}
                description={stopped ? `${said}, Atlas is stopped on this` : said}
                onOpen={() => open(need)}
                listKey={`work:${need.key}`}
              />
            );
          })}
        </HomeRows>
      </HomeSection>
    </div>
  );
}

function AreaCard({
  area,
  view,
  counted,
  waits,
}: {
  area: Area;
  view: AreaView;
  /** What the area counts is read, so its numbers are true. */
  counted: boolean;
  /** Atlas can't be reached, or its model is off: a start does nothing. */
  waits: boolean;
}) {
  const navigator = useNavigator();
  const chats = useStore(useChatStores().sessions.$sessions).sessions.filter(
    (chat) => chat.area === area.id,
  );
  const { working, progress } = useWorking(chats.map((chat) => chat.id));
  const { ordered } = useStartOrder(area, view.starters);
  const startHere = useStartHere(area);
  const startStarter = useStartStarter();
  const starts = ordered.filter((one) => one.canRun).slice(0, MOST_STARTS);
  const running = chats.find((chat) => working.has(chat.id));
  const runProgress = running ? progress.get(running.id) : undefined;
  const count = view.needs.length;
  const status = counted ? areaStatus(count, view.actsThisWeek) : null;
  // A start that only reads begins here and is placed in the area, as on its page; one that waits
  // for more words or acts in another app opens a new chat with its words, as ⌘K's starts do.
  const press = (starter: ListedStarter) => {
    if (waits) return;
    if (starter.whole && !starter.acts) startHere(starter.say, starter.id);
    else startStarter(starter, area.id);
  };
  const subtitle = status ?? AREA_SUBTITLE[area.id];
  return (
    <article
      aria-label={area.label}
      data-work-card={area.id}
      className="flex flex-col gap-3 rounded-sheet bg-paper-2 p-4 shadow-(--shadow-card)"
    >
      <div className="flex items-center gap-3">
        <span
          aria-hidden="true"
          className="grid size-[34px] flex-none place-items-center rounded-[10px] bg-paper text-ink-2 shadow-(--shadow-line)"
        >
          <Icon name={area.icon} size="s" />
        </span>
        <div className="flex min-w-0 flex-1 flex-col">
          <h3 className="m-0 text-title font-medium text-ink">{area.label}</h3>
          {subtitle && <span className="truncate text-meta text-ink-3">{subtitle}</span>}
        </div>
        {count > 0 && (
          <span
            aria-hidden="true"
            data-work-count=""
            className="grid h-5 min-w-5 place-items-center rounded-full bg-paper-3 px-1.5 text-faint font-medium text-ink shadow-(--shadow-line)"
          >
            {count}
          </span>
        )}
        <Button
          type="button"
          variant="ghost"
          size="sm"
          aria-label={openArea(area)}
          onClick={() => navigator.go(area.id)}
        >
          {WORK.open}
          <Icon name="right" size="xs" />
        </Button>
      </div>
      {running && (
        <RunningBar
          inset
          title={runningTitle(running)}
          progress={runProgress ?? null}
          onOpen={() => navigator.go("session", { id: running.id })}
        />
      )}
      {starts.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {starts.map((one) => (
            <Button
              key={one.id}
              type="button"
              variant="start"
              size="sm"
              data-work-start=""
              aria-disabled={waits || undefined}
              onClick={() => press(one)}
            >
              <Icon name={starterMark(area, one)} size="s" />
              {one.title}
            </Button>
          ))}
        </div>
      )}
      {view.connected.length > 0 && (
        <div className="mt-auto border-t border-hair-2 pt-2.5">
          <Apps apps={view.connected} />
        </div>
      )}
    </article>
  );
}

/** Full-width Make studio card below Areas: explains what Make creates across all areas. */
function MakeStudioSection({ waits }: { waits: boolean }) {
  const make = areaById("make");
  const navigator = useNavigator();
  const { chat } = useChatStores();
  const engine = useEngine();
  const published = useQuery(allPublishedQuery(engine)).data?.files ?? [];
  const count = piecesFrom(published, []).length;
  if (!make) return null;
  const subtitle = count > 0 ? makePieces(count) : WORK.makeAbout;
  return (
    <section aria-labelledby="work-studio" className="flex flex-col gap-3">
      <SectionLabel id="work-studio">{WORK.studio}</SectionLabel>
      <div
        data-work-make=""
        className="flex flex-col gap-3 rounded-sheet bg-paper-2 p-4 shadow-(--shadow-card)"
      >
        <div className="flex items-center gap-3">
          <span
            aria-hidden="true"
            className="grid size-[34px] flex-none place-items-center rounded-[10px] bg-paper text-ink-2 shadow-(--shadow-line)"
          >
            <Icon name={make.icon} size="s" />
          </span>
          <div className="flex min-w-0 flex-1 flex-col">
            <h3 className="m-0 text-title font-medium text-ink">{make.label}</h3>
            <span className="truncate text-meta text-ink-3">{subtitle}</span>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            aria-label={openArea(make)}
            onClick={() => navigator.go("make")}
          >
            {WORK.open}
            <Icon name="right" size="xs" />
          </Button>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {MAKE_PROMPTS.map((prompt) => (
            <Button
              key={prompt.label}
              type="button"
              variant="quiet"
              size="sm"
              aria-disabled={waits || undefined}
              onClick={() => {
                if (waits) return;
                startSession(chat, navigator, `Make ${prompt.words}`, {
                  from: { area: "make", starter: null },
                });
              }}
            >
              <Icon name={KIND_MARK[prompt.kind]} size="xs" />
              {prompt.label}
            </Button>
          ))}
        </div>
      </div>
    </section>
  );
}

/** The apps connected for an area: each one's mark, then their names. */
function Apps({ apps }: { apps: readonly Connector[] }) {
  if (apps.length === 0) return null;
  return (
    <span className="flex min-w-0 items-center gap-1.5 text-faint text-ink-3">
      {apps.slice(0, 4).map((app) => (
        <AppLogo key={app.id} app={app} />
      ))}
      <span className="ml-0.5 min-w-0 truncate">{apps.map((app) => app.name).join(", ")}</span>
    </span>
  );
}

function AppLogo({ app }: { app: Connector }) {
  const logo = logoOf(connectorId(app));
  const icon = logo ? undefined : iconOf(connectorId(app));
  return (
    <span
      aria-hidden="true"
      className={cn(
        "grid size-6 flex-none place-items-center rounded-[6px] bg-paper text-ink-2 shadow-(--shadow-line)",
        !logo && !icon && "text-label font-medium",
      )}
    >
      {logo ? (
        <svg viewBox="0 0 24 24" fill="currentColor" className="size-3.5">
          <path d={logo.d} />
        </svg>
      ) : icon ? (
        <img src={icon} alt="" className="size-3.5 object-contain" />
      ) : (
        (app.monogram || app.name).slice(0, 2)
      )}
    </span>
  );
}
