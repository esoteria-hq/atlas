// The top bar: the menu key on a narrow window, the crumbs with Back, and a stretch that drags the
// window.
// Ported from old Atlas apps/desktop/src/renderer/paper/shell/Shell.tsx `Bar`.
import { useStore } from "@nanostores/react";
import { Fragment, useSyncExternalStore } from "react";
import { useKeptOnPage, useSaidOnPage, useTryAgain } from "../../components/atlas-out";
import { Icon } from "../../components/icon";
import { TalkKey } from "../../components/voice-keys";
import { Button } from "../../components/ui/button";
import { toast } from "../../components/toast";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { sectionLabel } from "./nav";
import { useSetTopBarEndSlot, useShellMeta } from "./screen-meta";
import { comingBack } from "./keep-place";
import { useHealth } from "../../api/health";
import { blockedConnections, useNeeds } from "../../api/needs";
import { useHealthLineDismissed } from "../../store/dismissed-lines";
import { useShownReach } from "../../store/reach";
import { useEngineUpdateTransitioning } from "../../store/self-hosting";
import { REACH_WORDS, SHOWING_LAST } from "../../../shared/reach";
import { type KeyNotice, dictateKeyWord, keyNotices } from "../../../shared/key-health";
import { useKeysHealth } from "../../lib/use-keys-health";
import { composeKeyName, computerWord } from "../../lib/platform";

export function TopBar({
  folded,
  lights,
  draggable = true,
  onMenu,
}: {
  folded: boolean;
  lights: boolean;
  draggable?: boolean;
  onMenu: () => void;
}) {
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const meta = useShellMeta();
  const setEndSlot = useSetTopBarEndSlot();
  const crumbs = meta?.crumbs.length ? meta.crumbs : [[sectionLabel(nav.section)] as const];
  const parent = crumbs.at(-2)?.[1];
  const heading = usePageHeading();
  const canBack = crumbs.length > 1 || navigator.canGoBack();
  const deep = crumbs.length > 1;

  return (
    <header
      data-top-bar=""
      className={cn(
        "@container/bar relative z-1 flex h-12 flex-none items-center gap-3 px-4",
        lights && folded && "pl-7",
        meta?.hideBar && "min-[760px]:hidden",
      )}
    >
      <Button
        variant="ghost"
        size="icon"
        className="hidden max-[760px]:inline-flex"
        aria-label="Menu"
        onClick={onMenu}
      >
        <Icon name="menu" />
      </Button>
      <nav
        aria-label="Breadcrumb"
        className="flex min-w-0 shrink-[999] items-center gap-2 text-meta text-ink-3"
      >
        {deep && canBack && (
          <Button
            variant="ghost"
            size="icon-sm"
            className="flex-none"
            aria-label="Back"
            onClick={() => (meta?.back ? meta.back() : navigator.back(parent?.[0] ?? "home"))}
          >
            <Icon name="left" size="s" />
          </Button>
        )}
        {deep &&
          crumbs
            .slice(0, -1)
            .filter(([label]) => label !== heading)
            .map(([label, go], i, up) => (
              <Fragment key={`up-${label}`}>
                {go ? (
                  <button
                    type="button"
                    className="text-ink-3 transition-colors hover:text-ink"
                    onClick={() => {
                      comingBack({ section: go[0], id: go[1]?.id ?? null }, () =>
                        navigator.go(go[0], go[1]),
                      );
                    }}
                  >
                    {label}
                  </button>
                ) : (
                  <span className="text-ink-3">{label}</span>
                )}
                {i < up.length - 1 && <span className="text-ink-4">/</span>}
              </Fragment>
            ))}
        {deep && (
          <span aria-current="page" className="sr-only">
            {crumbs.at(-1)?.[0]}
          </span>
        )}
      </nav>
      <div
        aria-hidden="true"
        className={cn(draggable && "drag", "mx-3 min-w-0 flex-1 self-stretch")}
      />
      <BarLine />
      <TalkKey />
      <div ref={setEndSlot} className="no-drag flex flex-none items-center gap-1 empty:hidden" />
    </header>
  );
}

export function BarLine() {
  const health = useHealth();
  const alert = health.data;
  const navigator = useNavigator();
  const section = useStore(navigator.$nav).section;
  const { items } = useNeeds();
  const keys = useKeyTrouble();
  const engineUpdating = useEngineUpdateTransitioning();
  const computer = computerWord();
  const reach = useShownReach();
  const out = REACH_WORDS[reach].banner;
  const saidOnPage = useSaidOnPage();
  const kept = useKeptOnPage();
  const { tryAgain } = useTryAgain();
  const words = alert ? `${alert.text}. ${alert.detail}` : null;
  const { dismissed, dismiss } = useHealthLineDismissed(health.isSuccess && words === null);
  if (out) {
    if (engineUpdating) {
      return <TopBarLine name="Updating Atlas" text={`Updating Atlas on this ${computer}…`} />;
    }
    if (reach !== "offline") return <TopBarLine name={out.name} text={out.words} />;
    // The page says it itself where it has nothing to show.
    if (saidOnPage) return null;
    return (
      <TopBarLine
        name={out.name}
        text={kept ? `${out.words} ${SHOWING_LAST}` : out.words}
        act={{ label: "Try again", run: tryAgain }}
      />
    );
  }
  if (alert?.kind === "model") {
    if (section === "home") return null;
    return (
      <TopBarLine
        text={`${alert.text}.`}
        detail={alert.detail}
        act={
          alert.action === "start_plan"
            ? { label: "Start a plan", run: () => void window.atlas.account.startPlan() }
            : alert.action === "open_model"
              ? {
                  label:
                    alert.modelKind === "plan_limit" ? "Switch model" : "Open Settings › Models",
                  run: () => navigator.go("settings", { tab: "model" }),
                }
              : undefined
        }
      />
    );
  }
  if (keys)
    return (
      <TopBarLine
        text={keys.title}
        detail={keys.body}
        yields
        act={{ label: "Fix", run: () => navigator.go("settings", { tab: "keys" }) }}
      />
    );
  if (!alert) return null;
  if (words === dismissed) return null;
  if (alert.kind === "browser") {
    const command = alert.command;
    return (
      <TopBarLine
        text={`${alert.text}.`}
        detail={alert.detail}
        yields
        act={command ? { label: "Copy command", run: () => void copyCommand(command) } : undefined}
        onClose={() => dismiss(words)}
      />
    );
  }
  const connector = alert.connector;
  if (alert.kind === "connection" && section === "connectors") return null;
  if (
    (section === "approvals" || section === "home") &&
    connector &&
    blockedConnections(items).has(connector)
  )
    return null;
  const more = alert.others > 0 ? ` and ${alert.others} more` : "";
  const text = alert.app ? `Atlas lost access to ${alert.app}${more}.` : `${alert.text}${more}.`;
  const detail = [alert.app && alert.account ? `${alert.account}.` : null, alert.detail]
    .filter(Boolean)
    .join(" ");
  return (
    <TopBarLine
      text={text}
      detail={detail}
      yields
      act={
        connector
          ? {
              label: "Reconnect",
              ...(alert.app ? { noun: alert.app } : {}),
              run: () => navigator.go("connectors", { id: connector }),
            }
          : undefined
      }
      onClose={() => dismiss(words)}
    />
  );
}

async function copyCommand(command: string): Promise<void> {
  const copied = (await window.atlas.clipboard?.writeText(command).catch(() => false)) ?? false;
  toast(copied ? "Command copied. Run it in a terminal on this computer." : command);
}

export function TopBarLine({
  name = "Atlas's health",
  text,
  detail,
  act,
  onClose,
  yields = false,
}: {
  name?: string;
  text: string;
  detail?: string;
  act?: { label: string; noun?: string; run: () => void } | undefined;
  onClose?: () => void;
  yields?: boolean;
}) {
  const whole = detail ? `${text} ${detail}` : text;
  const quiet = yields && (act || onClose);
  return (
    <div
      role="status"
      aria-label={name}
      data-bar-line=""
      title={whole}
      className={cn(
        "flex h-[30px] min-w-0 max-w-[min(520px,55%)] flex-[0_1_auto] items-center gap-1.5 rounded-[10px] bg-paper-2 pr-1 pl-3 text-meta shadow-(--shadow-card) [&:not(:has(button))]:pr-3",
        // Its words give way in a narrow window, and their room with them.
        quiet && "max-[1099px]:pl-1",
      )}
    >
      <span className={cn("min-w-0 truncate", "text-ink-2", quiet && "max-[1099px]:sr-only")}>
        {text}
      </span>
      {detail && <span className="sr-only"> {detail}</span>}
      {act && (
        <Button
          size="sm"
          variant="ghost"
          className="flex-none"
          title={quiet ? text : undefined}
          aria-label={act.noun ? `${act.label} ${act.noun}` : undefined}
          onClick={act.run}
        >
          {act.label}
          {quiet && act.noun && <span className="hidden max-[1099px]:inline"> {act.noun}</span>}
        </Button>
      )}
      {onClose && (
        <Button
          size="icon-sm"
          variant="ghost"
          className="flex-none"
          aria-label="Dismiss"
          title="Dismiss"
          onClick={onClose}
        >
          <Icon name="x" size="s" />
        </Button>
      )}
    </div>
  );
}

function usePageHeading(): string | null {
  return useSyncExternalStore(watchMain, pageHeading, () => null);
}

const pageHeading = (): string | null =>
  document.querySelector("main h1")?.textContent?.trim() ?? null;

function watchMain(changed: () => void): () => void {
  const root = document.querySelector("main") ?? document.body;
  const watch = new MutationObserver(changed);
  watch.observe(root, { childList: true, subtree: true, characterData: true });
  return () => watch.disconnect();
}

function useKeyTrouble(): KeyNotice | null {
  const health = useKeysHealth();
  const section = useStore(useNavigator().$nav).section;
  if (section === "settings") return null;
  if (!health.trouble && health.taken.length === 0) return null;
  const words = {
    dictate: dictateKeyWord(window.atlas.keys.now(), health, window.atlas.platform),
    compose: composeKeyName(),
    platform: window.atlas.platform,
  };
  return keyNotices(health, words)[0] ?? null;
}
