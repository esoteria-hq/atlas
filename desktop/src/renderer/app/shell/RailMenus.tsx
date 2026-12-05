// The rail's two menus: the Work row's, with the five areas, and the account row's at the foot.
import { useStore } from "@nanostores/react";
import { type ComponentProps, useId, useState } from "react";
import { useMailAccount } from "../../api/mail";
import { useRep } from "../../api/rep"; // allow-word: rep - the existing hook keeps its name
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { needYou } from "../connectors/connector-words";
import { useReadPageAhead } from "../page-reads";
import { companyLine, initials } from "../rolodex/people-words";
import { isAreaId, useStoppedIn } from "../work";
import { ACCOUNT_MENU, type Section, WORK } from "./nav";
import { RailIcon, StoppedMark } from "./RailIcon";
import { RailButton, RailCount, railPlace } from "./RailRow";
import { UPDATING, useInstallUpdate, useUpdateFoot } from "./use-update";

class MenuChoice {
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

function useStoppedInArea(): (section: Section) => boolean {
  const stoppedIn = useStoppedIn();
  return (section) => isAreaId(section) && stoppedIn(section) > 0;
}

export function WorkMenu({
  here,
  folded,
}: {
  /** The window is on one of the areas' pages. */
  here: boolean;
  folded: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [{ keyRef, choose, onCloseAutoFocus }] = useState(() => new MenuChoice());
  const stoppedInArea = useStoppedInArea();
  return (
    <DropdownMenu open={open} onOpenChange={setOpen}>
      <DropdownMenuTrigger asChild>
        <RailButton
          ref={keyRef}
          label="Work"
          here={here}
          folded={folded}
          stopped={WORK.some(({ section }) => stoppedInArea(section))}
          end={
            <RailIcon
              name="chev"
              size="xs"
              className="size-3.5 flex-none text-ink-3 [stroke-width:2]"
            />
          }
          onKeyDown={(event) => {
            if (event.key !== "ArrowRight") return;
            event.preventDefault();
            setOpen(true);
          }}
        >
          <RailIcon name="work" />
        </RailButton>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        look="rail"
        side="right"
        align="start"
        aria-label="Work"
        className="w-[220px]"
        onCloseAutoFocus={onCloseAutoFocus}
      >
        <div aria-hidden="true" className="label px-2.5 pt-1.5 pb-1">
          Work
        </div>
        <WorkItems choose={choose} stoppedInArea={stoppedInArea} />
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function WorkItems({
  choose,
  stoppedInArea,
}: {
  choose: (go: () => void) => void;
  stoppedInArea: (section: Section) => boolean;
}) {
  const navigator = useNavigator();
  const { lit } = railPlace(useStore(navigator.$nav));
  const readAhead = useReadPageAhead();
  const stoppedId = useId();
  return (
    <>
      {WORK.map((area) => {
        const stopped = stoppedInArea(area.section);
        return (
          <DropdownMenuItem
            key={area.section}
            aria-current={area.section === lit ? "page" : undefined}
            aria-describedby={stopped ? stoppedId : undefined}
            onPointerEnter={() => readAhead(area.section)}
            onFocus={() => readAhead(area.section)}
            onSelect={() => choose(() => navigator.go(area.section))}
          >
            <RailIcon name={area.icon} size="s" />
            <span className="min-w-0 flex-1 truncate">{area.label}</span>
            {stopped && <StoppedMark />}
          </DropdownMenuItem>
        );
      })}
      <span id={stoppedId} hidden>
        Atlas is stopped on something here
      </span>
    </>
  );
}

export function AccountMenu({
  folded,
  here,
  lost,
  connectors,
}: {
  folded: boolean;
  here: boolean;
  lost: number;
  connectors: number;
}) {
  const name = useRep().data?.name?.trim() || "You";
  const mailbox = useMailAccount().data?.account ?? null;
  const domain = mailbox ? companyLine({ email: mailbox }) : null;
  const [open, setOpen] = useState(false);
  const waiting = useUpdateFoot(folded).waiting;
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
            line={lost ? "Connectors need a look" : domain}
            lost={lost > 0}
            waiting={waiting}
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
          className={folded ? "w-[232px]" : "w-(--radix-dropdown-menu-trigger-width)"}
          onCloseAutoFocus={onCloseAutoFocus}
        >
          <AccountItems
            choose={choose}
            account={mailbox ?? domain}
            mailbox={mailbox}
            lost={lost}
            connectors={connectors}
            waiting={waiting}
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
}: {
  choose: (go: () => void) => void;
  account: string | null;
  mailbox: string | null;
  lost: number;
  connectors: number;
  waiting: boolean;
}) {
  const navigator = useNavigator();
  const { lit, onAccount } = railPlace(useStore(navigator.$nav));
  const readAhead = useReadPageAhead();
  const { busy, install } = useInstallUpdate();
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
      <DropdownMenuSeparator />
      {waiting && (
        <DropdownMenuItem disabled={busy} onSelect={() => void install()}>
          <RailIcon name="upload" size="s" className="size-[17px]" />
          <span className="min-w-0 flex-1 truncate">{busy ? UPDATING : "Restart to update"}</span>
        </DropdownMenuItem>
      )}
      {ACCOUNT_MENU.map((page) => (
        <DropdownMenuItem
          key={page.section}
          aria-label={
            page.section === "connectors" && lost ? `${page.label}, ${needYou(lost)}` : undefined
          }
          aria-current={page.section === lit ? "page" : undefined}
          onPointerEnter={() => readAhead(page.section)}
          onFocus={() => readAhead(page.section)}
          onSelect={() => choose(() => navigator.go(page.section))}
        >
          <RailIcon name={page.icon} size="s" className="size-[17px]" />
          <span className="min-w-0 flex-1 truncate">{page.label}</span>
          {page.section === "connectors" && connectors > 0 && (
            <RailCount tone="ink">{connectors}</RailCount>
          )}
        </DropdownMenuItem>
      ))}
    </>
  );
}

function AccountRow({
  name,
  line,
  lost,
  waiting,
  folded,
  here,
  ...trigger
}: {
  name: string;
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
      <span
        aria-hidden="true"
        className="relative grid size-7 flex-none place-items-center rounded-full bg-paper-3 text-[max(10px,0.6875rem)] font-medium text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
      >
        {name === "You" ? "" : initials(name)}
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
          <RailIcon
            name="chevu"
            size="xs"
            className="size-3.5 flex-none text-ink-3 [stroke-width:2]"
          />
        </>
      )}
    </button>
  );
}
