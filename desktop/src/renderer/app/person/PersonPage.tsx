// A person's, a company's, a deal's or a topic's Rolodex page (.scratch/rolodex-wiki/spec.md, The
// app; docs/adr/2026-10-23-the-rolodex-is-an-llm-wiki-of-markdown-pages.md,
// docs/adr/2026-11-26-deals-and-topics-get-rolodex-pages.md): the markdown Atlas wrote
// below the page's top block, said to the user as the engine shows it (`shown_body`; the page's
// ask hands Atlas the words as written), its `[[links]]` opening the linked page in place and its source links
// opening the source note beside it; the top block's facts around it (title, company, how to reach
// them, who owes what, deals, labels, Left out) and the pages it is tied to. Fix is the foot box:
// the user's words go to Atlas, which changes the page now (page.ask on the Rolodex page), so the
// app never edits markdown itself. Remind me (by their address) and History (each change with
// Undo). The page opens on its path, or on a handle the page holds, and reads again on every
// rolodex.changed.
import { useStore } from "@nanostores/react";
import { Fragment, type ReactNode, useRef, useState } from "react";
import { useMeetings } from "../../api/meetings";
import { pageRefOf, type RolodexPage, useRolodexPage } from "../../api/rolodex-pages";
import { useRepZone } from "../../api/settings";
import { useSources } from "../../api/sources";
import { Icon } from "../../components/icon";
import { AtlasLine, type LineAct, Page, Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { useNavigator } from "../../store/nav";
import { useReach } from "../../store/reach";
import { PageAsk } from "../page-ask/PageAsk";
import { rolodexPageAsk } from "../page-ask/page-asks";
import { askInBackground, useBackground } from "../session";
import { useScreenMeta } from "../shell/screen-meta";
import { PageHistory, SourceNote } from "./PageDrawers";
import { FactsBar } from "./PageFacts";
import { AtGlance, FoldedPage } from "./PageGlance";
import { pageLine } from "./page-line";
import { placeOfLink } from "./page-links";
import { useRovingList } from "../../components/use-roving-list";
import { ReminderSheet, useReminder } from "./Reminder";
import { isReminderAsk } from "./reminder-words";
import { dayWindow, endOf } from "../calendar";
import { firstNameOf, initials, kindWord, newestTouch, touchParts, useOpenPage } from "../rolodex";

export function PersonPage() {
  const nav = useStore(useNavigator().$nav);
  const id = (nav.id ?? "").trim();
  const ref = id ? pageRefOf(id) : null;
  const read = useRolodexPage(ref);
  const missing = !id || read.data === null;
  useScreenMeta({
    crumbs: [["Rolodex", ["rolodex"]], [missing ? "Not found" : (read.data?.entry.name ?? "")]],
  });
  if (missing) return <Missing named={!!id} />;
  return <OnePage key={id} read={read} />;
}

/** No page is at the path or holds the handle: say so, with the way back. */
function Missing({ named }: { named: boolean }) {
  const navigator = useNavigator();
  const text = named
    ? "Atlas has no page for them in your Rolodex yet."
    : "No one was named, so there is no page to show.";
  return (
    <Page
      title="Not in your Rolodex"
      icon="people"
      measure="read"
      line={
        <AtlasLine
          text={text}
          acts={[
            {
              label: "Back to Rolodex",
              run: () => navigator.go("rolodex"),
              primary: true,
              effect: "goes",
              doing: "Going back to your Rolodex",
            },
          ]}
        />
      }
    />
  );
}

/** What is open beside the page: a source note, History, or Remind me. */
type Beside = { source: string } | "history" | "remind" | null;

/** How the page names them in its own words: a person's first name, a company's name. */
const shortName = (page: RolodexPage) =>
  page.entry.kind === "person" ? firstNameOf(page.entry.name) : page.entry.name;

/** The page's first email address, which reminders go by. */
const addressOf = (page: RolodexPage | null) =>
  page?.handles.find((handle) => handle.includes("@")) ?? null;

function OnePage({ read }: { read: ReturnType<typeof useRolodexPage> }) {
  const page = read.data ?? null;
  const offline = useStore(useReach().$reach) === "offline";
  const open = useOpenPage();
  const sources = useSources();
  const askField = useRef<HTMLTextAreaElement>(null);
  const [beside, setBeside] = useState<Beside>(null);
  // eslint-disable-next-line react/purity -- a clock read in render, until ESO-308 moves it to useNow
  const now = new Date().getTime();
  const short = page ? shortName(page) : "";
  const email = addressOf(page);
  // Reminders are proactivity's: none set until this Atlas does them.
  const reminds = sources.backs.proactivity && !!email;
  const remind = useReminder(reminds ? email : null, short, offline);
  const follow = (href: string) => {
    const place = placeOfLink(href);
    if (!place) return null;
    return "page" in place ? () => open(place.page) : () => setBeside({ source: place.source });
  };
  const fix = () => askField.current?.focus();
  return (
    <Page
      docked={!!page}
      measure="read"
      head={
        <PageHead page={page} now={now} onOpen={open}>
          <HeadKeys
            ready={!!page}
            onRemind={reminds ? () => setBeside("remind") : null}
            reminded={remind.reminder ? `A reminder is already set for ${short}` : null}
            onHistory={() => setBeside("history")}
          />
        </PageHead>
      }
      line={<PageLine read={read} short={short} remind={remind} onFix={fix} />}
    >
      {/* Their page alone, never a card: a draft to them waits on Needs you (the user, 2026-11-07). */}
      {!page ? (
        read.isError ? null : (
          <Skeleton />
        )
      ) : (
        <Body page={page} now={now} follow={follow} onOpen={open} />
      )}
      {page && (
        <PageAsk
          key={page.entry.path}
          field={askField}
          take={(words) =>
            reminds && email && isReminderAsk(words) ? remind.set({ email, text: words }) : null
          }
          spec={rolodexPageAsk({
            path: page.entry.path,
            name: page.entry.name,
            short,
            role: [page.entry.title, page.entry.company_name].filter(Boolean).join(", ") || null,
            body: page.body.split("\n"),
          })}
          kept={`rolodex-page:${page.entry.path}`}
          keep={`person:${page.entry.path}`}
        />
      )}
      {beside !== null && typeof beside === "object" && (
        <SourceNote path={beside.source} onClose={() => setBeside(null)} />
      )}
      {beside === "history" && page && (
        <PageHistory path={page.entry.path} offline={offline} onClose={() => setBeside(null)} />
      )}
      {beside === "remind" && email && (
        <ReminderSheet
          email={email}
          first={short}
          offline={offline}
          onSet={remind.set}
          onClose={() => setBeside(null)}
        />
      )}
    </Page>
  );
}

/** The page's keys: Remind me (where reminders are set) and History. Fix is the line and the box
 * at the foot, not a third door here (REDESIGN-R5 15.20). */
function HeadKeys({
  ready,
  onRemind,
  reminded,
  onHistory,
}: {
  ready: boolean;
  /** Null where no reminder can be set: no address, or an Atlas that sets none. */
  onRemind: (() => void) | null;
  /** Why Remind me waits: a reminder is already set. */
  reminded: string | null;
  onHistory: () => void;
}) {
  return (
    <>
      {onRemind && (
        <Button
          variant="ghost"
          size="sm"
          onClick={onRemind}
          disabled={!!reminded}
          title={reminded ?? undefined}
        >
          <Icon name="clock" size="xs" />
          Remind me
        </Button>
      )}
      <Button variant="ghost" size="sm" onClick={onHistory} disabled={!ready}>
        <Icon name="layers" size="xs" />
        History
      </Button>
    </>
  );
}

/** Their initials and name; under it their title and company (the company opening its page),
 * then what they are and when last in touch; the page's keys beside them. */
function PageHead({
  page,
  now,
  onOpen,
  children,
}: {
  page: RolodexPage | null;
  now: number;
  onOpen: (path: string) => void;
  children: ReactNode;
}) {
  const zone = useRepZone();
  const entry = page?.entry;
  const word = entry ? kindWord(entry) : null;
  const touch =
    entry?.kind === "person"
      ? touchParts(entry, now, zone, newestTouch(page?.sections ?? []))
      : null;
  // R133: what comes from their record (the kind, the day) is content; "Last in touch" is Atlas's.
  const sub = [
    word ? (
      <span key="word" data-content="">
        {word}
      </span>
    ) : null,
    touch ? (
      <span key="touch">
        {touch.lead}
        {touch.day && (
          <>
            {" "}
            <span data-content="">{touch.day}</span>
          </>
        )}
      </span>
    ) : null,
  ].filter(Boolean);
  return (
    <div className="flex flex-wrap items-center gap-4">
      <span
        aria-hidden="true"
        className="grid size-14 flex-none place-items-center rounded-full bg-paper-3 text-[1.125rem] text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
      >
        {entry ? initials(entry.name) : null}
      </span>
      <div className="flex min-w-[220px] flex-1 flex-col gap-0.5">
        <h1
          tabIndex={-1}
          data-content=""
          className="m-0 font-display text-page font-normal [overflow-wrap:anywhere] max-[760px]:text-[22px]"
        >
          {entry?.name ?? ""}
        </h1>
        {(entry?.title || entry?.company) && (
          <span data-content="" className="text-meta text-ink-2">
            {entry.title}
            {entry.title && entry.company ? ", " : ""}
            {entry.company && (
              <button
                type="button"
                onClick={() => entry.company && onOpen(entry.company)}
                className="rounded-[6px] underline decoration-hair underline-offset-[3px] hover:text-ink"
              >
                {entry.company_name ?? entry.company}
              </button>
            )}
          </span>
        )}
        {sub.length > 0 && (
          <span className="text-faint text-ink-3">
            {sub.map((part, i) => (
              <Fragment key={i}>
                {i > 0 && " · "}
                {part}
              </Fragment>
            ))}
          </span>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-1.5">{children}</div>
    </div>
  );
}

/** A meeting with them today that hasn't ended: the calendar names its people by name or
 * address. */
function useMeetingWith(page: RolodexPage | null, now: number) {
  const [todayFrom, todayTo] = dayWindow(new Date(now));
  const today = useMeetings(todayFrom, todayTo).data?.meetings ?? [];
  if (!page) return null;
  const theirs = new Set(
    [page.entry.name, ...page.handles].map((said) => said.trim().toLowerCase()),
  );
  return (
    today.find(
      (m) => endOf(m) > now && m.attendees.some((name) => theirs.has(name.trim().toLowerCase())),
    ) ?? null
  );
}

/** The page's Atlas line (page-line.tsx), or that it is opening or unreachable; its orb is a key
 * to Fix. Something handed to Atlas is drafted in a chat of its own: the user stays here. */
function PageLine({
  read,
  short,
  remind,
  onFix,
}: {
  read: ReturnType<typeof useRolodexPage>;
  short: string;
  remind: ReturnType<typeof useReminder>;
  onFix: () => void;
}) {
  const navigator = useNavigator();
  const background = useBackground();
  // eslint-disable-next-line react/purity -- a clock read in render, until ESO-308 moves it to useNow
  const now = new Date().getTime();
  const zone = useRepZone();
  const page = read.data ?? null;
  const meeting = useMeetingWith(page, now);
  if (read.isError && !page) {
    const again: LineAct = {
      label: "Try again",
      run: () => void read.refetch(),
      primary: true,
      effect: "goes",
      doing: "Trying again",
    };
    return (
      <AtlasLine
        text="Atlas can't reach this page right now. Nothing on it changed."
        acts={[again]}
      />
    );
  }
  if (!page) return <AtlasLine text="Atlas is opening this page." />;
  const fixKey = { cue: `Fix ${short}'s page`, seen: "ask for a fix", run: onFix };
  const line = pageLine(
    { page, short, reminder: remind.reminder, meeting, now, zone },
    {
      cancelReminder: remind.cancelSet,
      doIt: (what) =>
        askInBackground(
          background,
          `${what} (${page.entry.name}, Rolodex page ${page.entry.path})`,
          "Atlas is on it. A message it drafts waits in Needs you unless one of your rules lets it go.",
        ),
      openMeeting: (m) => navigator.go("meeting", { id: m.id }),
    },
  );
  // Nothing to say: no line; the box at the page's foot is the page's one invitation (R52).
  if (line.text === null) return null;
  return <AtlasLine text={line.text} acts={line.acts} ask={fixKey} />;
}

/** The page's facts in one bar, then its overview and its sections folded, each the page's whole
 * width. */
function Body({
  page,
  now,
  follow,
  onOpen,
}: {
  page: RolodexPage;
  now: number;
  follow: (href: string) => (() => void) | null;
  onOpen: (path: string) => void;
}) {
  // R54: the facts' bar, its links while it is open, and the page's section keys are one list the
  // arrows walk, in the order they sit; ArrowDown from rest lands on the bar, the first of them.
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLDivElement>({ fromRest: true });
  return (
    // R52: parts on the page, 32 px between them.
    <div ref={ref} onKeyDown={onKeyDown} onFocus={onFocus} className="flex min-w-0 flex-col gap-8">
      <FactsBar page={page} now={now} onOpen={onOpen} />
      {page.overview && <AtGlance overview={page.overview} />}
      <FoldedPage page={page} follow={follow} />
    </div>
  );
}
