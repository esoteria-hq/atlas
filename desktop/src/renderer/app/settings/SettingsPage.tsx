// Settings (old Atlas apps/desktop/src/renderer/views/atlas/SettingsScreen.tsx, SettingsFrame.tsx):
// the list of sections on the left (Account, Auto-review, What Atlas brings you, Voice and keys,
// Billing, Invite, Model, Vault, Privacy, This Mac on a Mac, Where Atlas runs, then Updates behind
// a line) and one
// section at a time beside it in one column, its own title level with Settings', then its groups.
// Every section is a link
// (`settings` with its `tab`); a link with no tab, or one the window doesn't show, opens the first.
// Only a setting something reads is a control here; a row that only states a fact isn't shown.
import { useStore } from "@nanostores/react";
import { type ReactNode, useEffect, useId, useRef } from "react";
import { useSelfHosted } from "../../api/self-hosted";
import { Icon } from "../../components/icon";
import { Page } from "../../components/page";
import { ROVING_ROW, useRovingList } from "../../components/use-roving-list";
import { nextFrame } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useScreenMeta } from "../shell/screen-meta";
import { AccountTab } from "./AccountTab";
import { BillingTab } from "./BillingTab";
import { BringingTab } from "./BringingTab";
import { InviteTab } from "./InviteTab";
import { ModelTab } from "./ModelTab";
import { PrivacyTab } from "./PrivacyTab";
import { KeysTab } from "./KeysTab";
import { PermissionsTab } from "./PermissionsTab";
import { ReachTab } from "./ReachTab";
import { type SettingsTab, shownTabs, TABS } from "./settings-parts";
import { UpdatesTab } from "./UpdatesTab";
import { VaultTab } from "./VaultTab";
import { WhereAtlasRunsTab } from "./WhereAtlasRunsTab";

/** Each section's page. */
const PAGES: Readonly<Record<SettingsTab, () => ReactNode>> = {
  account: () => <AccountTab />,
  reach: () => <ReachTab />,
  bringing: () => <BringingTab />,
  keys: () => <KeysTab />,
  billing: () => <BillingTab />,
  invite: () => <InviteTab />,
  model: () => <ModelTab />,
  vault: () => <VaultTab />,
  permissions: () => <PermissionsTab />,
  privacy: () => <PrivacyTab />,
  where: () => <WhereAtlasRunsTab />,
  updates: () => <UpdatesTab />,
};

/** The section a link names, when this window shows it; else the first it shows. */
export function sectionOf(tab: string | null | undefined, selfHosted: boolean): SettingsTab {
  const shown = shownTabs(selfHosted);
  return shown.find(([key]) => key === tab)?.[0] ?? shown[0]?.[0] ?? "account";
}

export function SettingsPage() {
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const selfHosted = useSelfHosted();
  const here = sectionOf(nav.tab, selfHosted);
  const label = TABS.find(([key]) => key === here)?.[1] ?? "";
  // A section a link named is a level down; Settings opened from the rail is the rail's page, and so
  // is its first section (Account, where "You" opens it): no crumb back to the page already open.
  const levelDown = nav.tab === here && here !== TABS[0]?.[0];
  useScreenMeta({
    crumbs: levelDown ? [["Settings", ["settings"]], [label]] : [["Settings"]],
  });
  const body = useRef<HTMLDivElement>(null);
  // The tab column is a list the arrows walk (REDESIGN-R5 3.3).
  const {
    ref: walkRef,
    onKeyDown: walkKeys,
    onFocus: walkFocus,
  } = useRovingList<HTMLElement>({ fromRest: true });
  // The keyboard's place in the column is the section that shows (Rule C.4): a section shown by
  // anything but the column's own keys (Escape up the crumb, Back) takes the place from the one
  // the keyboard was on.
  useEffect(() => {
    const at = document.activeElement;
    if (!(at instanceof HTMLElement) || at.dataset.tab === undefined || at.dataset.tab === here)
      return;
    at.closest("nav")
      ?.querySelector<HTMLElement>(`[data-tab="${CSS.escape(here)}"]`)
      ?.focus({ preventScroll: true });
  }, [here]);
  // A new section opens at its top; one that opened a field to edit (Edit rule's rule, focused as
  // it showed) brings that field into view instead, which a long list would leave below.
  useEffect(() => {
    const focused = document.activeElement;
    if (focused && focused !== body.current && body.current?.contains(focused))
      focused.scrollIntoView?.({ block: "center" });
    else body.current?.closest("main")?.scrollTo?.({ top: 0 });
  }, [here]);
  return (
    <Page title="Settings" ownTitle>
      <div className="grid grid-cols-[200px_minmax(0,1fr)] items-start gap-x-9 max-[760px]:grid-cols-1 max-[760px]:gap-y-5">
        <div className="sticky top-3 flex flex-col gap-5 max-[760px]:static max-[760px]:gap-3">
          <h1
            tabIndex={-1}
            className="m-0 font-display text-page outline-none max-[760px]:text-page-narrow"
          >
            Settings
          </h1>
          <nav
            ref={walkRef}
            onKeyDown={(event) => {
              // Rule C.4: Return or ArrowRight on a section moves into its pane, on its first
              // control; the arrows move through the sections and the pane follows them.
              if (event.key === "ArrowRight" || event.key === "Enter") {
                const tab =
                  event.target instanceof HTMLElement ? event.target.dataset.tab : undefined;
                if (tab) {
                  event.preventDefault();
                  if (tab !== here) navigator.go("settings", { tab });
                  nextFrame(() => firstControl(body.current)?.focus());
                  return;
                }
              }
              walkKeys(event);
              if (!STEPS.has(event.key)) return;
              const at = document.activeElement;
              const tab = at instanceof HTMLElement ? at.dataset.tab : undefined;
              if (tab && tab !== here) navigator.replace("settings", { tab });
            }}
            onFocus={walkFocus}
            aria-label="Settings"
            className="flex flex-col gap-0.5 max-[760px]:flex-row max-[760px]:flex-wrap max-[760px]:gap-1"
          >
            {shownTabs(selfHosted).map(([key, word, icon]) => (
              <TabKey
                key={key}
                tab={key}
                icon={icon}
                here={key === here}
                apart={key === "updates"}
                onClick={() => navigator.go("settings", { tab: key })}
              >
                {word}
              </TabKey>
            ))}
          </nav>
        </div>
        <div
          ref={body}
          key={here}
          className="min-w-0"
          // R142 (G6): Escape on a control in the pane returns focus to the pane's section in the
          // list, never to nothing (a menu or dialog open over it takes its own Escape first).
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
          {PAGES[here]()}
        </div>
      </div>
    </Page>
  );
}

/** The keys that walk the section list. */
const STEPS = new Set(["ArrowDown", "ArrowUp", "Home", "End"]);

/** A section pane's first control, for Return or ArrowRight on its name. */
function firstControl(pane: HTMLElement | null): HTMLElement | null {
  return (
    pane?.querySelector<HTMLElement>(
      'button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex="0"], [role="switch"]',
    ) ?? null
  );
}

/** One section's page, one column at most 640 px wide: its own title first, level with the page's
 * Settings, and no intro sentence under it (REDESIGN-R5 14); then its groups. */
export function SettingsFrame({ tab, children }: { tab: SettingsTab; children: ReactNode }) {
  const label = TABS.find(([key]) => key === tab)?.[1] ?? "";
  const heading = useId();
  return (
    <section
      id={`settings-${tab}`}
      aria-labelledby={heading}
      className="flex min-w-0 max-w-[640px] flex-col gap-7"
    >
      <h2 id={heading} className="m-0 mt-1 text-[20px] leading-[1.3] font-bold text-ink">
        {label}
      </h2>
      {children}
    </section>
  );
}

function TabKey({
  tab,
  icon,
  here,
  apart,
  onClick,
  children,
}: {
  tab: string;
  icon: Parameters<typeof Icon>[0]["name"];
  here: boolean;
  /** Set apart from the sections above it by a line (Updates). */
  apart: boolean;
  onClick: () => void;
  children: string;
}) {
  return (
    <>
      {apart && (
        <span
          aria-hidden="true"
          className="mx-2.5 my-2 h-px bg-hair max-[760px]:mx-1 max-[760px]:my-0 max-[760px]:h-auto max-[760px]:w-px"
        />
      )}
      <button
        data-raw="tab"
        type="button"
        {...ROVING_ROW}
        data-tab={tab}
        aria-current={here ? "page" : undefined}
        onClick={onClick}
        className={cn(
          "flex w-full items-center gap-2.5 rounded-inset px-2.5 py-[8px] text-left text-ink-3 max-[760px]:w-auto max-[760px]:flex-none",
          "[@media(hover:hover)]:hover:bg-paper-3",
          here && "bg-paper-3",
        )}
      >
        <Icon name={icon} size="s" />
        <b className={cn("text-body", here ? "font-medium text-ink" : "font-normal text-ink-2")}>
          {children}
        </b>
      </button>
    </>
  );
}
