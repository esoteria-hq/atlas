// Settings: the list of sections on the left and one section at a time beside it.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/SettingsScreen.tsx and
// SettingsFrame.tsx.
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
import { CodingTab } from "./CodingTab";
import { ImageTab } from "./ImageTab";
import { InviteTab } from "./InviteTab";
import { LanguageTab } from "./LanguageTab";
import { PrivacyTab } from "./PrivacyTab";
import { KeysTab } from "./KeysTab";
import { PermissionsTab } from "./PermissionsTab";
import { ReachTab } from "./ReachTab";
import { SearchTab } from "./SearchTab";
import { SkillsTab } from "./SkillsTab";
import { SpeechTab } from "./SpeechTab";
import { type SettingsTab, shownTabs, TABS } from "./settings-parts";
import { TellUsTab } from "./TellUsTab";
import { UpdatesTab } from "./UpdatesTab";
import { VaultTab } from "./VaultTab";
import { WhereAtlasRunsTab } from "./WhereAtlasRunsTab";

const PAGES: Readonly<Record<SettingsTab, () => ReactNode>> = {
  account: () => <AccountTab />,
  reach: () => <ReachTab />,
  bringing: () => <BringingTab />,
  keys: () => <KeysTab />,
  billing: () => <BillingTab />,
  invite: () => <InviteTab />,
  model: () => <LanguageTab />,
  speech: () => <SpeechTab />,
  search: () => <SearchTab />,
  image: () => <ImageTab />,
  coding: () => <CodingTab />,
  skills: () => <SkillsTab />,
  vault: () => <VaultTab />,
  permissions: () => <PermissionsTab />,
  privacy: () => <PrivacyTab />,
  where: () => <WhereAtlasRunsTab />,
  updates: () => <UpdatesTab />,
  tellUs: () => <TellUsTab />,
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
  const visible = shownTabs(selfHosted);
  const footStart = visible.find(([key]) => key === "updates" || key === "tellUs")?.[0];
  const here = sectionOf(nav.tab, selfHosted);
  const label = TABS.find(([key]) => key === here)?.[1] ?? "";
  const levelDown = nav.tab === here && here !== TABS[0]?.[0];
  useScreenMeta({
    crumbs: levelDown ? [["Settings", ["settings"]], [label]] : [["Settings"]],
  });
  const body = useRef<HTMLDivElement>(null);
  const {
    ref: walkRef,
    onKeyDown: walkKeys,
    onFocus: walkFocus,
  } = useRovingList<HTMLElement>({ fromRest: true });
  useEffect(() => {
    const at = document.activeElement;
    if (!(at instanceof HTMLElement) || at.dataset.tab === undefined || at.dataset.tab === here)
      return;
    at.closest("nav")
      ?.querySelector<HTMLElement>(`[data-tab="${CSS.escape(here)}"]`)
      ?.focus({ preventScroll: true });
  }, [here]);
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
            {visible.map(([key, word, icon]) => (
              <TabKey
                key={key}
                tab={key}
                icon={icon}
                here={key === here}
                apart={key === footStart}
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

const STEPS = new Set(["ArrowDown", "ArrowUp", "Home", "End"]);

function firstControl(pane: HTMLElement | null): HTMLElement | null {
  return (
    pane?.querySelector<HTMLElement>(
      'button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex="0"], [role="switch"]',
    ) ?? null
  );
}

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
