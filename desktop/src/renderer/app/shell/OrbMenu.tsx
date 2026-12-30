// What a press on the orb lists: the chats Atlas is at work in, what is stopped on the user, what
// was done today, and the way to Search or ask.
import { onPcKeyboard } from "../../lib/platform";
import { useRef } from "react";
import { type Need, needWords } from "../../api/needs";
import { useTodayActivity } from "../../api/today-activity";
import { lightOfIcon } from "../../components/icon-light";
import { AppPlate } from "../approvals/app-logo";
import { Plate } from "../../components/plate";
import {
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
} from "../../components/ui/dropdown-menu";
import { Icon } from "../../components/icon";
import { oweFocus } from "../../components/orb/orb-air";
import { Keycap } from "../../components/ui/keycap";
import { WorkingDots } from "../../components/working-dots";
import { useNavigator } from "../../store/nav";
import { needIcon, needLogo } from "../needs/need-marks";

/** What can't wait, the same things Needs you counts under Now. */
export const stoppedOnYou = (items: readonly Need[]): readonly Need[] =>
  items.filter((need) => need.stops && !need.heldBy && !need.leaving);

/** A few of each; the rest are in the rail and on Needs you. */
const MOST = 3;

export function OrbMenu({
  working,
  stopped,
  onSearch,
}: {
  working: readonly { id: string; name: string }[];
  stopped: readonly Need[];
  onSearch: () => void;
}) {
  const navigator = useNavigator();
  const more = stopped.length - MOST;
  // What is picked opens once the menu has gone, and has the focus. Search or ask takes it from the
  // orb, and gives it back there when it is put away.
  const picked = useRef<(() => void) | null>(null);
  const pick = (go: () => void) => () => {
    picked.current = go;
  };
  return (
    <DropdownMenuContent
      align="start"
      sideOffset={10}
      collisionPadding={16}
      className="w-[320px]"
      onCloseAutoFocus={(event) => {
        const go = picked.current;
        if (!go) return;
        picked.current = null;
        event.preventDefault();
        go();
      }}
    >
      {working.length > 0 && (
        <>
          <Heading>At work</Heading>
          {working.slice(0, MOST + 1).map((chat) => (
            <DropdownMenuItem
              key={chat.id}
              onSelect={pick(() => navigator.go("session", { id: chat.id }))}
            >
              <span className="grid w-8 flex-none place-items-center">
                <WorkingDots />
              </span>
              <span className="min-w-0 flex-1 truncate" data-content="">
                {chat.name}
              </span>
            </DropdownMenuItem>
          ))}
          <DropdownMenuSeparator />
        </>
      )}
      {stopped.length > 0 && (
        <>
          <Heading>Stopped until you answer</Heading>
          {stopped.slice(0, more === 1 ? MOST + 1 : MOST).map((need) => (
            <DropdownMenuItem
              key={need.key}
              className="group/need h-11"
              onSelect={pick(() =>
                navigator.go(
                  "approvals",
                  need.from === "approval" ? { tab: need.part.card.id } : { id: need.work.id },
                ),
              )}
            >
              <NeedLead need={need} />
              <span className="min-w-0 flex-1 truncate font-medium" data-content="">
                {needWords(need).title}
              </span>
              <Icon
                name="right"
                size="s"
                className="text-ink-3 opacity-0 group-data-[highlighted]/need:opacity-100"
              />
            </DropdownMenuItem>
          ))}
          {more > 1 && (
            <DropdownMenuItem onSelect={pick(() => navigator.go("approvals"))}>
              <span className="w-8 flex-none" />
              <span className="text-ink-3">{more} more</span>
            </DropdownMenuItem>
          )}
          <DropdownMenuSeparator />
        </>
      )}
      <DropdownMenuItem onSelect={pick(() => navigator.go("trail"))}>
        <Lead name="clock" />
        <span className="min-w-0 flex-1">What Atlas did</span>
        <DoneToday />
      </DropdownMenuItem>
      <DropdownMenuItem
        onSelect={pick(() => {
          oweFocus();
          onSearch();
        })}
      >
        <Lead name="search" />
        <span className="min-w-0 flex-1">Search or ask</span>
        <Keycap>{onPcKeyboard() ? "Ctrl K" : "⌘K"}</Keycap>
      </DropdownMenuItem>
      <p className="m-0 mt-1 border-t border-hair-2 px-2.5 pt-2 pb-1 text-faint text-ink-3">
        Drag the orb onto anything to ask about it
      </p>
    </DropdownMenuContent>
  );
}

function NeedLead({ need }: { need: Need }) {
  const logo = needLogo(need);
  const icon = needIcon(need);
  return logo ? (
    <AppPlate id={logo} light={lightOfIcon(icon) ?? "amber"} deep small />
  ) : (
    <Plate icon={icon} tone="ink" />
  );
}

function Heading({ children }: { children: string }) {
  return <div className="px-2.5 pt-1.5 pb-1 text-faint font-medium text-ink-3">{children}</div>;
}

function Lead({ name }: { name: "clock" | "search" }) {
  return (
    <span className="grid w-8 flex-none place-items-center">
      <Icon name={name} />
    </span>
  );
}

function DoneToday() {
  const done = useTodayActivity().acted.length;
  return done > 0 ? <span className="text-ink-3">{done} today</span> : null;
}
