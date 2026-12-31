// The orb: Atlas. There is one, drawn here once. It is the sun over every page (AtlasSun.tsx); a
// press brings it down into the page's box, and in a chat it sits in the chat's own. In a box, or
// with a second button, a press lists what Atlas is doing. Pulled away and set down on a thing, it
// asks about that thing; set down in the open, it stays there.
import "../../components/orb/orb.css";
import { useStore } from "@nanostores/react";
import { createContext, use, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { useNeeds } from "../../api/needs";
import { Orb } from "../../components/orb/Orb";
import { $perch, orbHome } from "../../components/orb/orb-air";
import { holdOrb, useCarry, useOrbHand, useOrbVoice } from "../../components/orb/orb-hand";
import { DropdownMenu, DropdownMenuTrigger } from "../../components/ui/dropdown-menu";
import { useNavigator } from "../../store/nav";
import { $seated } from "../../store/orb-seat";
import { atWork, IDLE, turnOf } from "../../store/turns";
import { useChatStores } from "../session/chat-context";
import { sessionName } from "../session/session-name";
import { OrbMenu, stoppedOnYou } from "./OrbMenu";
import { reach } from "../../components/orb/use-reach";

/** Opens Search or ask, which the shell holds; with a thing's name, ready to ask about it. */
export const OpenSearch = createContext<(about?: string) => void>(() => undefined);

const SAID = {
  listening: "Atlas, listening",
  speaking: "Atlas, speaking",
  working: "Atlas, at work",
  alerting: "Atlas, stopped until you answer",
  idle: "Atlas, ready",
} as const;

/** The chats Atlas is at work in now. */
function useAtWork(): readonly { id: string; name: string }[] {
  const { chat, sessions } = useChatStores();
  const turns = useStore(chat.$turns);
  const list = useStore(sessions.$sessions);
  return [...turns.entries()]
    .filter(([, one]) => atWork(turnOf(one, IDLE)))
    .map(([id]) => {
      const session = list.sessions.find((each) => each.id === id);
      return { id, name: session ? sessionName(session) : "A chat" };
    });
}

/** Drawn once by the shell, whichever box it is sitting in. */
export function PageOrb() {
  const openSearch = use(OpenSearch);
  const navigator = useNavigator();
  const working = useAtWork();
  const stopped = stoppedOnYou(useNeeds().items);
  useOrbHand();
  const voice = useOrbVoice();
  const { carried, onPointerDown, pressed } = useCarry(openSearch);
  const seated = useStore($seated);
  const away = seated === "sun" || seated === "perch";
  const { $nav } = navigator;
  const [openAt, setOpenAt] = useState<number | null>(null);
  // Its menu is drawn from the first time it is opened, so work ending elsewhere draws no menu.
  const [opened, setOpened] = useState(false);
  const setOpen = (open: boolean) => {
    if (open) setOpened(true);
    setOpenAt(open ? $nav.get().visit : null);
  };
  // Whether, not where: the orb is on every page, and going between them must not draw its menu
  // again while it is shut.
  const open = useSyncExternalStore($nav.listen, () => openAt === $nav.get().visit);
  const state =
    voice ?? (working.length > 0 ? "working" : stopped.length > 0 ? "alerting" : "idle");
  return createPortal(
    <>
      <DropdownMenu open={open} onOpenChange={setOpen}>
        <DropdownMenuTrigger asChild>
          <button
            type="button"
            data-raw="tile"
            data-page-orb={state}
            aria-label={SAID[state]}
            aria-haspopup={away ? undefined : "menu"}
            aria-description={
              away ? "Press to talk to Atlas; Down for what they are doing" : undefined
            }
            title={carried ? undefined : SAID[state]}
            className="orb-key flex-none"
            onPointerDown={onPointerDown}
            onClick={() => {
              if (!pressed()) return;
              if (away) reach(openSearch);
              else setOpen(true);
            }}
            onContextMenu={(event) => {
              event.preventDefault();
              setOpen(true);
            }}
            onDoubleClick={() => $perch.set(null)}
            onKeyDown={(event) => {
              // Return and Space reach as a press does, before the menu's trigger takes them.
              const presses = away && (event.key === "Enter" || event.key === " ");
              if (!presses && event.key !== "ArrowDown") return;
              event.preventDefault();
              if (!presses) setOpen(true);
              else if (!event.repeat) reach(openSearch);
            }}
          >
            <Orb size={54} bead state={state} onDrawn={holdOrb} />
          </button>
        </DropdownMenuTrigger>
        {opened && <OrbMenu working={working} stopped={stopped} onSearch={() => openSearch()} />}
      </DropdownMenu>
      {carried && (
        <span
          key={carried.over}
          data-side={carried.side}
          className="orb-says w-max truncate rounded-inset bg-ink px-2.5 py-1.5 text-meta font-medium text-paper-2 shadow-(--shadow-pop)"
        >
          {carried.over ? `Ask about ${carried.over}` : "Set me on anything to ask about it"}
        </span>
      )}
    </>,
    orbHome(),
  );
}
