// Settings: grouped navigation on the left and one section at a time beside it.
import { useStore } from "@nanostores/react";
import { Fragment, type ReactNode, useEffect, useId, useRef } from "react";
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
import { InviteTab } from "./InviteTab";
import { KeysTab } from "./KeysTab";
import { type ModelSubTab, ModelsTab } from "./ModelsTab";
import { PermissionsTab } from "./PermissionsTab";
import { PrivacyTab } from "./PrivacyTab";
import { ReachTab } from "./ReachTab";
import { SearchTab } from "./SearchTab";
import { type SettingsTab, shownTabs, TAB_GROUP, TABS } from "./settings-parts";
import { UpdatesTab } from "./UpdatesTab";
import { VaultTab } from "./VaultTab";
import { WhereAtlasRunsTab } from "./WhereAtlasRunsTab";

function modelSubOf(tab: string | null | undefined): ModelSubTab {
  if (tab === "speech") return "speech";
  if (tab === "image") return "image";
  return "language";
}

/** The section a link names, when this window shows it; speech and image links open Models. */
export function sectionOf(tab: string | null | undefined, selfHosted: boolean): SettingsTab {
  const normalized = tab === "speech" || tab === "image" ? "model" : tab;
  const shown = shownTabs(selfHosted);
  return shown.find(([key]) => key === normalized)?.[0] ?? shown[0]?.[0] ?? "account";
}

function renderSection(here: SettingsTab, rawTab: string | null | undefined): ReactNode {
  switch (here) {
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
    case "image":
      return <ModelsTab key={modelSubOf(rawTab)} initialSub={modelSubOf(rawTab)} />;
    case "search":
      return <SearchTab />;
    case "coding":
      return <CodingTab />;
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
  }
}

export function SettingsPage() {
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const selfHosted = useSelfHosted();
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
  const visible = shownTabs(selfHosted);
  return (
    <Page title="Settings" ownTitle>
      <div className="grid grid-cols-[204px_minmax(0,1fr)] items-start gap-x-9 max-[760px]:grid-cols-1 max-[760px]:gap-y-5">
        <div className="sticky top-3 flex flex-col gap-4 max-[760px]:static max-[760px]:gap-3">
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
            {visible.map(([key, word, icon], index) => {
              const group = TAB_GROUP[key];
              const prev = index > 0 ? visible[index - 1] : undefined;
              const prevGroup = prev ? TAB_GROUP[prev[0]] : undefined;
              const showGroup = group !== undefined && group !== prevGroup;
              return (
                <Fragment key={key}>
                  {showGroup && (
                    <span
                      aria-hidden="true"
                      className="px-2.5 pt-2.5 pb-1 text-[10.5px] font-bold tracking-[0.04em] text-ink-3 uppercase first:pt-0 max-[760px]:hidden"
                    >
                      {group}
                    </span>
                  )}
                  <TabKey
                    tab={key}
                    icon={icon}
                    here={key === here}
                    apart={key === "updates"}
                    onClick={() => navigator.go("settings", { tab: key })}
                  >
                    {word}
                  </TabKey>
                </Fragment>
              );
            })}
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
          {renderSection(here, nav.tab)}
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

export function SettingsFrame({
  tab,
  action,
  children,
}: {
  tab: SettingsTab;
  action?: ReactNode;
  children: ReactNode;
}) {
  const normalized = tab === "speech" || tab === "image" ? "model" : tab;
  const label = TABS.find(([key]) => key === normalized)?.[1] ?? "";
  const heading = useId();
  return (
    <section
      id={`settings-${normalized}`}
      aria-labelledby={heading}
      className="flex min-w-0 max-w-[640px] flex-col gap-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id={heading} className="m-0 mt-1 text-[20px] leading-[1.3] font-bold text-ink">
          {label}
        </h2>
        {action && <div className="flex items-center gap-2">{action}</div>}
      </div>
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
          "flex w-full items-center gap-2.5 rounded-inset px-2.5 py-[7px] text-left text-ink-3 max-[760px]:w-auto max-[760px]:flex-none",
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
