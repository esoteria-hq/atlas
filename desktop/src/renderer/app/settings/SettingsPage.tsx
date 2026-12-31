// Settings: seven sections on the left and one at a time beside it, each holding the parts a link
// can name.
import { useStore } from "@nanostores/react";
import { Fragment, type ReactNode, useEffect, useRef } from "react";
import { useSelfHosted } from "../../api/self-hosted";
import { Icon, type IconName } from "../../components/icon";
import { Lamp } from "../../components/lamp";
import { Page } from "../../components/page";
import { ROVING_ROW, useRovingList } from "../../components/use-roving-list";
import { after, nextFrame } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { REVEALED } from "../shell/reveal-row";
import { useScreenMeta } from "../shell/screen-meta";
import { AccountTab } from "./AccountTab";
import { BillingTab } from "./BillingTab";
import { BringingTab } from "./BringingTab";
import { ComputerAdvanced } from "./ComputerAdvanced";
import { CodingTab } from "./CodingTab";
import { InviteTab } from "./InviteTab";
import { KeysTab } from "./KeysTab";
import { type ModelSubTab, ModelsTab } from "./ModelsTab";
import { PermissionsTab } from "./PermissionsTab";
import { PrivacyTab } from "./PrivacyTab";
import { ReachTab } from "./ReachTab";
import { SafetyTab } from "./SafetyTab";
import { SearchTab } from "./SearchTab";
import { type SettingsTab, shownSections, shownTabs } from "./settings-parts";
import { StopTab } from "./StopTab";
import { TellUsTab } from "./TellUsTab";
import { UpdatesTab } from "./UpdatesTab";
import { VaultTab } from "./VaultTab";
import { WhereAtlasRunsTab } from "./WhereAtlasRunsTab";

function modelSubOf(tab: string | null | undefined): ModelSubTab {
  if (tab === "speech" || tab === "audio") return "audio";
  if (tab === "image") return "image";
  if (tab === "video") return "video";
  if (tab === "decision") return "decision";
  if (tab === "embeddings") return "embeddings";
  return "language";
}

/** The section a link names, when this window shows it; model sub-tab links open Models. */
export function sectionOf(tab: string | null | undefined, selfHosted: boolean): SettingsTab {
  const normalized =
    tab === "speech" ||
    tab === "audio" ||
    tab === "image" ||
    tab === "video" ||
    tab === "decision" ||
    tab === "embeddings"
      ? "model"
      : tab;
  const shown = shownTabs(selfHosted);
  return shown.find(([key]) => key === normalized)?.[0] ?? shown[0]?.[0] ?? "account";
}

function renderPart(part: SettingsTab, rawTab: string | null | undefined): ReactNode {
  switch (part) {
    case "account":
      return <AccountTab />;
    case "reach":
      return <ReachTab />;
    case "bringing":
      return <BringingTab />;
    case "keys":
      return <KeysTab />;
    case "billing":
      return <BillingTab />;
    case "invite":
      return <InviteTab />;
    case "model":
    case "speech":
    case "audio":
    case "image":
    case "video":
    case "decision":
    case "embeddings":
      return <ModelsTab key={modelSubOf(rawTab)} initialSub={modelSubOf(rawTab)} />;
    case "search":
      return <SearchTab />;
    case "coding":
      return <CodingTab />;
    case "stop":
      return <StopTab />;
    case "safety":
      return <SafetyTab />;
    case "vault":
      return <VaultTab />;
    case "permissions":
      return <PermissionsTab />;
    case "privacy":
      return <PrivacyTab />;
    case "where":
      return <WhereAtlasRunsTab />;
    case "updates":
      return <UpdatesTab />;
    case "tellUs":
      return <TellUsTab />;
  }
}

/** Tell us is reached from the account menu alone, so it is a page of Settings and no row of it. */
const TELL_US = { id: "tellUs", label: "Tell us", parts: ["tellUs"] } as const;

export function SettingsPage() {
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const selfHosted = useSelfHosted();
  const visible = shownSections(selfHosted);
  const part = sectionOf(nav.tab, selfHosted);
  const open =
    part === "tellUs"
      ? TELL_US
      : (visible.find((section) => section.parts.includes(part)) ?? visible[0] ?? TELL_US);
  const here = open.id;
  const first = open.parts[0];
  useScreenMeta({
    // The list beside each section is the way back, so there is no arrow to one.
    crumbs: [["Settings"]],
    ...(nav.tab && here !== visible[0]?.id ? { title: open.label } : {}),
  });
  const body = useRef<HTMLDivElement>(null);
  const {
    ref: walkRef,
    onKeyDown: walkKeys,
    onFocus: walkFocus,
  } = useRovingList<HTMLElement>({ fromRest: true });
  const goTo = (id: string | undefined, how: "go" | "replace") => {
    const tab = visible.find((section) => section.id === id)?.parts[0];
    if (tab && id !== here) navigator[how]("settings", { tab });
  };
  useEffect(() => {
    const at = document.activeElement;
    if (!(at instanceof HTMLElement) || at.dataset.tab === undefined || at.dataset.tab === here)
      return;
    at.closest("nav")
      ?.querySelector<HTMLElement>(`[data-tab="${CSS.escape(here)}"]`)
      ?.focus({ preventScroll: true });
  }, [here]);
  // A section opens at its top, or at the part a link names.
  useEffect(() => {
    const focused = document.activeElement;
    if (focused && focused !== body.current && body.current?.contains(focused)) {
      focused.scrollIntoView?.({ block: "center" });
      return undefined;
    }
    if (part !== first) return landOn(`settings-${part}`, body.current);
    body.current?.closest("main")?.scrollTo?.({ top: 0 });
    return undefined;
  }, [here, part, first, nav.opened]);
  return (
    <Page title="Settings">
      <div className="mt-10 grid grid-cols-[196px_minmax(0,1fr)] items-start gap-x-12 max-[760px]:grid-cols-1 max-[760px]:gap-y-5">
        <nav
          ref={walkRef}
          onKeyDown={(event) => {
            if (event.key === "ArrowRight" || event.key === "Enter") {
              const id = event.target instanceof HTMLElement ? event.target.dataset.tab : undefined;
              if (id) {
                event.preventDefault();
                goTo(id, "go");
                nextFrame(() => firstControl(body.current)?.focus());
                return;
              }
            }
            // Up from a section is the first, as Escape goes up from any page inside another.
            const top = visible[0]?.id;
            if (event.key === "Escape" && !event.repeat && here !== top) {
              event.preventDefault();
              goTo(top, "go");
              return;
            }
            walkKeys(event);
            if (!STEPS.has(event.key)) return;
            const at = document.activeElement;
            goTo(at instanceof HTMLElement ? at.dataset.tab : undefined, "replace");
          }}
          onFocus={walkFocus}
          aria-label="Settings"
          className="sticky top-3 -ml-2.5 flex flex-col gap-0.5 max-[760px]:static max-[760px]:ml-0 max-[760px]:flex-row max-[760px]:flex-wrap"
        >
          {visible.map(({ id, label, icon, parts }) => (
            <TabKey
              key={id}
              tab={id}
              icon={icon}
              here={id === here}
              onClick={() => navigator.go("settings", { tab: parts[0] ?? id })}
            >
              {label}
            </TabKey>
          ))}
        </nav>
        <div className="set-pane">
          <div
            ref={body}
            key={here}
            className="set-body"
            onKeyDown={(event) => {
              if (event.key !== "Escape" || event.defaultPrevented || event.repeat) return;
              if (event.nativeEvent.isComposing) return;
              const section = document.querySelector<HTMLElement>(
                `nav[aria-label="Settings"] [data-tab="${CSS.escape(here)}"]`,
              );
              if (!section) return;
              event.preventDefault();
              section.focus();
            }}
          >
            {/* The lit row beside it says it already, so the title is for the ear. */}
            <h2 className={open === TELL_US ? "m-0 px-1 text-title font-medium" : "sr-only"}>
              {open.label}
            </h2>
            {open.parts.map((each) => (
              <Fragment key={each}>{renderPart(each, nav.tab)}</Fragment>
            ))}
            {here === "computer" && <ComputerAdvanced />}
          </div>
        </div>
      </div>
    </Page>
  );
}

/** How long a part's place is held while the parts above it are still being read. */
const SETTLE_MS = 1_500;

/** Brings a part to the top and keeps it there while what is above it fills in, until the user
 * moves the page themselves. */
function landOn(id: string, pane: HTMLElement | null): (() => void) | undefined {
  const at = document.getElementById(id);
  if (!at || !pane) return undefined;
  const land = () => at.scrollIntoView?.({ block: "start" });
  land();
  if (typeof ResizeObserver === "undefined") return undefined;
  const sized = new ResizeObserver(land);
  sized.observe(pane);
  const moves = ["wheel", "pointerdown", "keydown"] as const;
  const stop = () => {
    sized.disconnect();
    settled();
    for (const move of moves) window.removeEventListener(move, stop, { capture: true });
    pane.removeEventListener(REVEALED, stop, { capture: true });
  };
  // A link to one row inside the part goes on to that row.
  pane.addEventListener(REVEALED, stop, { capture: true });
  for (const move of moves) window.addEventListener(move, stop, { capture: true, passive: true });
  const settled = after(SETTLE_MS, stop);
  return stop;
}

const STEPS = new Set(["ArrowDown", "ArrowUp", "Home", "End"]);

function firstControl(pane: HTMLElement | null): HTMLElement | null {
  return (
    pane?.querySelector<HTMLElement>(
      'button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex="0"], [role="switch"]',
    ) ?? null
  );
}

function TabKey({
  tab,
  icon,
  here,
  onClick,
  children,
}: {
  tab: string;
  icon: IconName;
  here: boolean;
  onClick: () => void;
  children: string;
}) {
  return (
    <button
      data-raw="tab"
      type="button"
      {...ROVING_ROW}
      data-tab={tab}
      aria-current={here ? "page" : undefined}
      onClick={onClick}
      className={cn(
        "group relative flex h-9 w-full flex-none items-center gap-2.5 rounded-paper px-2.5 text-left text-body max-[760px]:w-auto",
        here ? "font-medium text-ink" : "text-ink-2 [@media(hover:hover)]:hover:text-ink",
      )}
    >
      {here && <Lamp group="settings" className="rounded-paper" />}
      <Icon name={icon} solid={here} className="relative flex-none" />
      <span className="relative">{children}</span>
    </button>
  );
}
