// The account row's menu at the rail's foot, opening upward at 260px so it sits cleanly past the
// rail: the account line, conditional update or lost-connector rows, Settings, Memory, Activity,
// and Send feedback.
import { Icon } from "../../components/icon";
import { useStore } from "@nanostores/react";
import { type ComponentProps, useState } from "react";
import { useMailAccount } from "../../api/mail";
import { useAccountView } from "../../api/plan";
import { useRep } from "../../api/rep"; // allow-word: rep - the existing hook keeps its name
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { Face } from "../../components/face";
import { onPcKeyboard } from "../../lib/platform";
import { cn } from "../../lib/utils";
import { useLastKnown, useTellMe } from "../../store/me";
import { useNavigator } from "../../store/nav";
import { $searching } from "../../store/searching";
import { needYou } from "../connectors/connector-words";
import { useReadPageAhead } from "../page-reads";
import { accountInitials, companyLine } from "../rolodex/people-words";
import type { Destination } from "./nav";
import { RailCount, railPlace } from "./RailRow";
import { UPDATING, useInstallUpdate, useUpdateFoot, useUpdateState } from "./use-update";

export class MenuChoice {
  private key: HTMLButtonElement | null = null;
  private chosen: (() => void) | null = null;

  readonly keyRef = (key: HTMLButtonElement | null): void => {
    this.key = key;
  };

  readonly choose = (go: () => void): void => {
    this.chosen = go;
  };

  readonly onCloseAutoFocus = (event: Event): void => {
    const go = this.chosen;
    if (!go) return;
    this.chosen = null;
    event.preventDefault();
    this.key?.focus({ preventScroll: true });
    go();
  };
}

const WORKSPACE_ITEMS: readonly Destination[] = [
  { section: "memory", label: "Memory", icon: "book" },
  { section: "trail", label: "Activity", icon: "clock" },
];

/** The account row at the rail's foot: the user's initials, their name and, under it, their
 * company's domain, or "Connectors need a look" with an ink dot on the initials while a connector
 * is lost, so the warning is never hidden in the menu; its name says it too. Its menu opens upward
 * at 260px (folded, beside the rail), by a click, Return or the Up arrow: the account line,
 * Settings, Memory, Activity, and Send feedback. */
export function AccountMenu({
  folded,
  here,
  lost,
  connectors,
  onFeedback,
}: {
  folded: boolean;
  here: boolean;
  lost: number;
  connectors: number;
  onFeedback?: (() => void) | undefined;
}) {
  const user = useRep().data;
  const mailRead = useMailAccount().data?.account ?? null;
  const signedUpAs = useAccountView().data?.email ?? null;
  const known = useLastKnown(
    user ? { name: user.name?.trim() ?? "", email: mailRead ?? signedUpAs } : null,
  );
  const userName = known?.name ?? "";
  const name = userName || "You";
  const mailbox = mailRead ?? (user ? null : (known?.email ?? null));
  const avatar = accountInitials(userName, mailbox ?? signedUpAs);
  useTellMe(
    userName || mailbox || signedUpAs || name,
    avatar,
    [mailbox, signedUpAs, ...(user?.addresses ?? [])].filter((one) => one !== null),
  );
  const domain = mailbox ? companyLine({ email: mailbox }) : null;
  const [open, setOpen] = useState(false);
  if (useStore($searching) && open) setOpen(false);
  const foot = useUpdateFoot(folded);
  const update = useUpdateState();
  const waiting = foot.waiting;
  const foldedWaiting =
    folded && update?.available && !update.moveRequired && update.phase === "waiting";
  const foldedMove = folded && update?.available && update.moveRequired;
  const [{ keyRef, choose, onCloseAutoFocus }] = useState(() => new MenuChoice());
  return (
    <>
      {!folded && (
        <div aria-hidden="true" data-rail-foot-rule="" className="mx-1.5 mb-1 h-px bg-hair-2" />
      )}
      <DropdownMenu open={open} onOpenChange={setOpen}>
        <DropdownMenuTrigger asChild>
          <AccountRow
            ref={keyRef}
            name={name}
            avatar={avatar}
            line={lost ? "Connectors need a look" : domain}
            lost={lost > 0}
            waiting={waiting || !!foldedWaiting || !!foldedMove}
            folded={folded}
            here={here}
            onKeyDown={(event) => {
              if (event.key !== "ArrowUp") return;
              event.preventDefault();
              setOpen(true);
            }}
          />
        </DropdownMenuTrigger>
        <DropdownMenuContent
          look="rail"
          side={folded ? "right" : "top"}
          align={folded ? "end" : "start"}
          aria-labelledby={undefined}
          aria-label="Account and settings"
          className={
            folded ? "w-[260px]" : "w-[max(260px,var(--radix-dropdown-menu-trigger-width))]"
          }
          onCloseAutoFocus={onCloseAutoFocus}
        >
          <AccountItems
            choose={choose}
            account={mailbox ?? domain}
            mailbox={mailbox}
            lost={lost}
            connectors={connectors}
            waiting={waiting}
            foldedWaiting={!!foldedWaiting}
            foldedMove={!!foldedMove}
            onFeedback={onFeedback}
          />
        </DropdownMenuContent>
      </DropdownMenu>
    </>
  );
}

function AccountItems({
  choose,
  account,
  mailbox,
  lost,
  connectors,
  waiting,
  foldedWaiting,
  foldedMove,
  onFeedback,
}: {
  choose: (go: () => void) => void;
  account: string | null;
  mailbox: string | null;
  lost: number;
  connectors: number;
  waiting: boolean;
  foldedWaiting: boolean;
  foldedMove: boolean;
  onFeedback?: (() => void) | undefined;
}) {
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const { lit, onAccount } = railPlace(nav);
  const readAhead = useReadPageAhead();
  const { busy, stopping, moving, install, stopAndInstall, moveToApplications } =
    useInstallUpdate();
  const settingsKey = onPcKeyboard() ? "Ctrl ," : "⌘,";
  return (
    <>
      <DropdownMenuItem
        variant="quiet"
        aria-label={mailbox ? `Account, ${mailbox}` : "Account"}
        aria-current={onAccount ? "page" : undefined}
        className="min-w-0"
        onSelect={() => choose(() => navigator.go("settings", { tab: "account" }))}
      >
        <span className="min-w-0 flex-1 truncate">{account ?? "Account"}</span>
      </DropdownMenuItem>
      {foldedMove && (
        <DropdownMenuItem disabled={moving} onSelect={() => void moveToApplications()}>
          <Icon name="upload" size="s" className="size-[17px]" />
          <span className="min-w-0 flex-1 truncate">Move to Applications</span>
        </DropdownMenuItem>
      )}
      {foldedWaiting && (
        <DropdownMenuItem disabled={stopping} onSelect={() => void stopAndInstall()}>
          <Icon name="clock" size="s" className="size-[17px]" />
          <span className="min-w-0 flex-1 truncate">{stopping ? UPDATING : "Stop and update"}</span>
        </DropdownMenuItem>
      )}
      {waiting && (
        <DropdownMenuItem disabled={busy} onSelect={() => void install()}>
          <Icon name="upload" size="s" className="size-[17px]" />
          <span className="min-w-0 flex-1 truncate">{busy ? UPDATING : "Restart to update"}</span>
        </DropdownMenuItem>
      )}
      {lost > 0 && (
        <DropdownMenuItem
          aria-label={`Connectors, ${needYou(lost)}`}
          aria-current={lit === "connectors" ? "page" : undefined}
          onPointerEnter={() => readAhead("connectors")}
          onFocus={() => readAhead("connectors")}
          onSelect={() => choose(() => navigator.go("connectors"))}
        >
          <Icon name="plug" size="s" className="size-[17px]" />
          <span className="min-w-0 flex-1 truncate">Connectors need a look</span>
          {connectors > 0 && <RailCount tone="ink">{connectors}</RailCount>}
        </DropdownMenuItem>
      )}
      <DropdownMenuItem
        aria-label="Settings"
        aria-current={lit === "settings" && nav.section === "settings" ? "page" : undefined}
        onPointerEnter={() => readAhead("settings")}
        onFocus={() => readAhead("settings")}
        onSelect={() => choose(() => navigator.go("settings"))}
      >
        <Icon name="gear" size="s" className="size-[17px]" />
        <span className="min-w-0 flex-1 truncate">Settings</span>
        <span aria-hidden="true" className="font-mono text-faint text-ink-3">
          {settingsKey}
        </span>
      </DropdownMenuItem>
      <DropdownMenuSeparator />
      {WORKSPACE_ITEMS.map((page) => (
        <DropdownMenuItem
          key={page.section}
          aria-current={nav.section === page.section ? "page" : undefined}
          onPointerEnter={() => readAhead(page.section)}
          onFocus={() => readAhead(page.section)}
          onSelect={() => choose(() => navigator.go(page.section))}
        >
          <Icon name={page.icon} size="s" className="size-[17px]" />
          <span className="min-w-0 flex-1 truncate">{page.label}</span>
        </DropdownMenuItem>
      ))}
      <DropdownMenuSeparator />
      <DropdownMenuItem
        onSelect={() =>
          choose(() => {
            if (onFeedback) onFeedback();
            else navigator.go("settings", { tab: "tellUs" });
          })
        }
      >
        <Icon name="chat" size="s" className="size-[17px]" />
        <span className="min-w-0 flex-1 truncate">Send feedback</span>
      </DropdownMenuItem>
    </>
  );
}

function AccountRow({
  name,
  avatar,
  line,
  lost,
  waiting,
  folded,
  here,
  ...trigger
}: {
  name: string;
  avatar: string;
  line: string | null;
  lost: boolean;
  waiting: boolean;
  folded: boolean;
  here: boolean;
} & ComponentProps<"button">) {
  return (
    <button
      data-raw="tab"
      type="button"
      aria-label={`${name}, account and settings${lost ? ", connectors need a look" : ""}${waiting ? ", an update is ready" : ""}`}
      title={folded ? name : undefined}
      {...trigger}
      aria-current={here ? "page" : undefined}
      className={cn(
        "flex min-w-0 items-center gap-2.5 rounded-[10px] px-2.5 py-2 text-left",
        folded && "[@media(max-height:674px)]:py-0.5",
        "data-[state=open]:bg-paper-3 [@media(hover:hover)]:hover:bg-paper-3",
        here && "bg-paper-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]",
        folded && "justify-center px-0",
      )}
    >
      <span aria-hidden="true" className="relative flex flex-none">
        <Face name={name} initials={avatar} />
        {(lost || waiting) && (
          <span
            data-rail-lost-dot=""
            className="absolute -top-px -right-px size-2 rounded-full bg-ink ring-2 ring-paper"
          />
        )}
      </span>
      {!folded && (
        <>
          <span className="flex min-w-0 flex-1 flex-col leading-[1.2] [&>*]:truncate">
            <b className="text-[0.8125rem] font-medium">{name}</b>
            {line && (
              <span className={cn("text-[max(10px,0.6875rem)]", lost ? "text-ink" : "text-ink-3")}>
                {line}
              </span>
            )}
          </span>
          <Icon name="chevu" size="xs" className="size-3.5 flex-none text-ink-3 [stroke-width:2]" />
        </>
      )}
    </button>
  );
}
