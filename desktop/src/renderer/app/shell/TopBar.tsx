// The top bar (old Atlas apps/desktop/src/renderer/paper/shell/Shell.tsx `Bar`): the menu key on a
// narrow window, the crumbs with Back, an empty stretch that drags the window, and the website's
// Talk to Atlas key. A newer Atlas is the rail's update card, not a note here. The drag stretch
// keeps 12px of plain bar on each side, so no drag region touches a control.
import { useStore } from "@nanostores/react";
import { Fragment, useSyncExternalStore } from "react";
import { Icon } from "../../components/icon";
import { TalkKey } from "../../components/voice-keys";
import { Button } from "../../components/ui/button";
import { toast } from "../../components/toast";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { sectionLabel } from "./nav";
import { useShellMeta } from "./screen-meta";
import { comingBack } from "./keep-place";
import { useHealth } from "../../api/health";
import { blockedConnections, useNeeds } from "../../api/needs";
import { useHealthLineDismissed } from "../../store/dismissed-lines";
import { useShownReach } from "../../store/reach";
import { REACH_WORDS } from "../../../shared/reach";
import { type KeyNotice, dictateKeyWord, keyNotices } from "../../../shared/key-health";
import { useKeysHealth } from "../../lib/use-keys-health";
import { composeKeyName } from "../../lib/platform";

export function TopBar({
  folded,
  lights,
  onMenu,
}: {
  folded: boolean;
  /** A Mac's traffic lights sit over the rail's top, and overhang it when folded. */
  lights: boolean;
  onMenu: () => void;
}) {
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const meta = useShellMeta();
  const crumbs = meta?.crumbs.length ? meta.crumbs : [[sectionLabel(nav.section)] as const];
  const parent = crumbs.at(-2)?.[1];
  // R108: a crumb never points at the page being shown (Settings › Vault's h1 is Settings).
  const heading = usePageHeading();
  const canBack = crumbs.length > 1 || navigator.canGoBack();
  // A page reached from the rail already says its name in its title: the bar names only where
  // you are once you are a level down (Rolodex / Marcus Lee).
  const deep = crumbs.length > 1;

  return (
    <header
      className={cn(
        "@container/bar flex h-12 flex-none items-center gap-3 px-4",
        lights && folded && "pl-7",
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
        {/* The page's own heading names it: the bar names only where it sits (Rolodex, then the
            person's page says "Marcus Lee" once). */}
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
                      // Up a crumb is coming back: the row left there gets focus again (Rule C.6).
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
      <div aria-hidden="true" className="drag mx-3 min-w-0 flex-1 self-stretch" />
      <BarLine />
      <TalkKey />
    </header>
  );
}

/** The top bar's one line (R29, R58): what is wrong for every page, said in the bar's right side,
 * one line of text, at most one key and a ×, inside the bar's 48 px, so it never pushes the page
 * down. The model's first (its AI model), as `health()` orders them; else the
 * first lost connection, by its app's name alone ("Atlas lost access to Slack."), with Reconnect,
 * which opens that connector's own drawer, and a × that puts that problem away until it is fixed
 * (live 2026-10-22: a lost Slack sat over every page until reconnected); a different one shows,
 * and so does the same one once it was fixed and comes back; else, on a Self-hosted Atlas, that
 * Atlas can't browse on this computer and why, with Copy command and the same ×, gone by itself
 * once its Chrome starts. Its whole words are its title and its description. */
export function BarLine() {
  const health = useHealth();
  const alert = health.data;
  const navigator = useNavigator();
  const section = useStore(navigator.$nav).section;
  const { items } = useNeeds();
  const keys = useKeyTrouble();
  // Atlas out of reach comes first: what the rest says is what it last had (R31).
  // R191: said once Atlas has been out of reach for 2 s, the moment main keys begin to wait.
  const out = REACH_WORDS[useShownReach()].banner;
  const words = alert ? `${alert.text}. ${alert.detail}` : null;
  // Nothing wrong now: what was dismissed is let go, so the same loss later is told again.
  const { dismissed, dismiss } = useHealthLineDismissed(health.isSuccess && words === null);
  if (out) return <TopBarLine name={out.name} text={out.words} />;
  if (alert?.kind === "model")
    return (
      <TopBarLine
        text={`${alert.text}.`}
        detail={alert.detail}
        act={
          alert.startsPlan
            ? { label: "Start a plan", run: () => void window.atlas.account.startPlan() }
            : alert.opensModel
              ? {
                  label: "Open Settings › Model",
                  run: () => navigator.go("settings", { tab: "model" }),
                }
              : undefined
        }
      />
    );
  // P45: key trouble is said in the window, after the model and before a lost connection: the
  // words Settings › Voice and keys prints for it, and Fix, which opens that section. Nothing in the
  // capsule, no notification.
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
  // A Self-hosted Atlas's own Chrome can't start: why on the line, what fixes it in its title, and
  // its key copies the command to run, as nothing in the window can run it.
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
  // A loss is said once on a page (R80): not on Connectors, whose line and tile say it with their
  // own key, nor on Needs you or Home while the lost connection's own card is listed there (R70);
  // once that card is set aside, Home draws the line again. The bar keeps its height, so nothing
  // moves.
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
              // Where the words give way, the key names its app (R80): "Reconnect Slack".
              noun: alert.app ?? undefined,
              run: () => navigator.go("connectors", { id: connector }),
            }
          : undefined
      }
      onClose={() => dismiss(words)}
    />
  );
}

/** Puts the command that lets Atlas browse again on the clipboard, and says where to run it. */
async function copyCommand(command: string): Promise<void> {
  const copied = (await window.atlas.clipboard?.writeText(command).catch(() => false)) ?? false;
  toast(copied ? "Command copied. Run it in a terminal on this computer." : command);
}

/** The slot itself: a line of words, an optional key and an optional ×. Named "Atlas's health"
 * (a page is already named Needs you). */
export function TopBarLine({
  name = "Atlas's health",
  text,
  detail,
  act,
  onClose,
  yields = false,
}: {
  /** The line's accessible name: Atlas's health, or Atlas out of reach ("Offline"). */
  name?: string;
  text: string;
  /** The rest, for the pointer's title and a screen reader. */
  detail?: string;
  /** `noun`: drawn after the label only where the words give way (R80). */
  act?: { label: string; noun?: string; run: () => void };
  onClose?: () => void;
  /** Under 1100 px of window the words give way to the key and the ×: drawn no more, still read
   * by a screen reader, and the key's title (R58). */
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
      className="flex h-[30px] min-w-0 max-w-[min(520px,55%)] flex-[0_1_auto] items-center gap-1.5 text-meta"
    >
      <span
        className={cn(
          "min-w-0 truncate",
          // R65: one quiet look for both health lines.
          "text-ink-2",
          quiet && "max-[1099px]:sr-only",
        )}
      >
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

/** The text of the page's own heading (`main h1`), followed as the page changes. */
function usePageHeading(): string | null {
  return useSyncExternalStore(watchMain, pageHeading, () => null);
}

const pageHeading = (): string | null =>
  document.querySelector("main h1")?.textContent?.trim() ?? null;

function watchMain(changed: () => void): () => void {
  // The bar mounts before the page's main: until it is there, the window's body is watched.
  const root = document.querySelector("main") ?? document.body;
  const watch = new MutationObserver(changed);
  watch.observe(root, { childList: true, subtree: true, characterData: true });
  return () => watch.disconnect();
}

/** The keys' first trouble as Settings › Voice and keys words it: the helper not hearing them, or a
 * key another app holds; null when they work (a key another app also opens on, or the globe key's
 * own use, is Settings' alone). Never on Settings itself, whose Voice and keys says it in place. */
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
