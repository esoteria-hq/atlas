// The rail's two menus, which keep its rows few so the chats under them have its room: the Work
// row's, beside the rail, with the five areas; and the account row's at the foot, opening upward,
// with the account line, a ready update the card isn't showing, What Atlas did, Connectors and
// Settings.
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
import { isAreaId, useAreaNeeds } from "../work";
import { ACCOUNT_MENU, type Section, WORK } from "./nav";
import { RailIcon, StoppedMark } from "./RailIcon";
import { RailButton, RailCount, railPlace } from "./RailRow";
import { UPDATING, useInstallUpdate, useUpdateFoot } from "./use-update";

/** A page chosen from a rail menu arrives as from a rail row: once the menu has closed on the
 * choice, focus is on its key, and only then does the page open, so the page takes focus from that
 * key as it would from a row (`keep-place.ts`, a page's arrival). Opened while the menu held focus,
 * the page would find focus moved by the user and leave it. Escape closes the menu back to its key
 * as before. Kept for the menu's life (`useState(() => new MenuChoice())`). */
class MenuChoice {
  private key: HTMLButtonElement | null = null;
  private chosen: (() => void) | null = null;

  /** The menu's key, as a ref. */
  readonly keyRef = (key: HTMLButtonElement | null): void => {
    this.key = key;
  };

  /** An item was chosen: `go` opens its page once the menu has closed. */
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

/** Whether Atlas is stopped on something in a work area (S3): the pause mark on its item, and on
 * the Work row while any area has it. A work area shows no count, only this mark. */
function useStoppedInArea(): (section: Section) => boolean {
  const needsIn = useAreaNeeds();
  return (section) => isAreaId(section) && needsIn(section).some((need) => need.when === "now");
}

/** The rail's one Work row: its menu opens beside the rail with the five areas, each with its icon
 * and, while Atlas is stopped on something there, the pause mark. The row reads as current on an
 * area's page and wears the pause mark while Atlas is stopped in any area. Return or the Right arrow
 * opens it, arrows walk it, Return opens an area, Escape closes it back to the row. */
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

/** The Work menu's areas, drawn only while it is open, so a page change redraws the menu only
 * then. */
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

/** The account row at the rail's foot: the user's initials, their name and, under it, their
 * company's domain, or "Connectors need a look" with an ink dot on the initials while a connector
 * is lost, so the warning is never hidden in the menu; its name says it too. Its menu opens upward
 * (folded, beside the rail), by a click, Return or the Up arrow: the account line, which opens
 * Settings' Account, then What Atlas did, Connectors with the count of lost connectors, and
 * Settings. */
export function AccountMenu({
  folded,
  here,
  lost,
  connectors,
}: {
  folded: boolean;
  /** The window is on Settings' Account or one of the menu's pages. */
  here: boolean;
  /** How many connectors are lost. */
  lost: number;
  /** The count Connectors draws: the lost ones Needs you does not already say (R70). */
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
      {/* The mockup's hairline over the account row, on the open rail only: the folded foot's room
          is measured (R211). */}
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
          // Named for what it holds, not after its key's name and line.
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

/** The account menu's lines, drawn only while it is open. */
function AccountItems({
  choose,
  account,
  mailbox,
  lost,
  connectors,
  waiting,
}: {
  choose: (go: () => void) => void;
  /** The account line's words: the mailbox, else the company's domain. */
  account: string | null;
  mailbox: string | null;
  lost: number;
  connectors: number;
  /** A ready update the card isn't showing: Restart to update waits here. */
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

/** The account menu's key: the initials (an ink dot on them while a connector is lost or an update
 * waits in the menu), and open, the name, its second line and the up-chevron. Its name says what
 * the dot stands for. */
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
  /** Under the name: the company's domain, or what needs a look. */
  line: string | null;
  /** A connector is lost: the line under the name says so in ink. */
  lost: boolean;
  /** A ready update waits in the menu (Restart to update). */
  waiting: boolean;
  folded: boolean;
  /** On Account or one of the menu's pages. */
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
