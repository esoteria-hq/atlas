// Atlas's window hearing the user's Compose words (heard.ts) and telling main whether it takes the
// key.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { useEffect, useRef } from "react";
import { after } from "../../lib/timers";
import { useEngine } from "../../api/engine-context";
import { useApprovals, waitingIds } from "../../store/approvals";
import { followSpokenReply } from "../../store/spoken-reply";
import { useNavigator } from "../../store/nav";
import { useScreenStore } from "../../store/screen";
import { useChatStores } from "../session/chat-context";
import { startSession } from "../session/start-session";
import { heardInAtlas, litForVerbs } from "./heard";
import { sectionLabel } from "./nav";
import { pageName, useShellMeta } from "./screen-meta";

export const $heardNotice = atom<{ notice: string; at: number } | null>(null);

export const $pressing = atom(false);

export const HEARD_NOTICE_MS = 10_000;

/**
 * Marks the page's root while main says the capsule holds the words; returns the unsubscribe, which
 * clears it.
 */
export function followCapsuleHolds(
  compose: Pick<Window["atlas"]["compose"], "onCapsuleHolds">,
  root: HTMLElement = document.documentElement,
): () => void {
  const off = compose.onCapsuleHolds?.((on) => root.toggleAttribute("data-capsule-holds", on));
  return () => {
    off?.();
    root.removeAttribute("data-capsule-holds");
  };
}

export function noteHeard(outcome: { kind: string; notice?: string }) {
  if ((outcome.kind !== "acted" && outcome.kind !== "refused") || !outcome.notice) return;
  const noted = { notice: outcome.notice, at: Date.now() };
  $heardNotice.set(noted);
  after(HEARD_NOTICE_MS, () => {
    if ($heardNotice.get() === noted) $heardNotice.set(null);
  });
}

export function useHeard(takeover: boolean) {
  const approvals = useApprovals();
  const engine = useEngine();
  const { chat } = useChatStores();
  const navigator = useNavigator();
  const screen = useStore(useScreenStore().$screen);
  const takesKey = !takeover && !(screen.showing && screen.holder === "user");
  const meta = useShellMeta();
  const section = useStore(navigator.$nav).section;
  const name = pageName(meta) || sectionLabel(section);
  const page = useRef(name);
  const takes = useRef(takesKey);
  const litAtKeyDown = useRef<string | null | undefined>(undefined);
  useEffect(() => {
    page.current = name;
    takes.current = takesKey;
  });
  useEffect(
    () =>
      window.atlas.compose.onHeard(async (hearing) =>
        !takes.current
          ? { kind: "unhandled" }
          : heardInAtlas(hearing, {
              read: (asked) => engine.request("compose.app_act", asked),
              drafts: () => waitingIds(approvals.$approvals.get()),
              page: () => page.current,
              litAtKeyDown: () => litAtKeyDown.current,
              follow: hearing.follow,
              newChat: (words, onScreen) => {
                if (
                  chat.$chat.get().connection !== "open" ||
                  !startSession(chat, navigator, words, { onScreen })
                )
                  return false;
                followSpokenReply(chat, hearing.follow);
                return true;
              },
            }).then((outcome) => {
              noteHeard(outcome);
              return outcome;
            }),
      ),
    [approvals, engine, chat, navigator],
  );
  useEffect(() => {
    const off = window.atlas.compose.onPressing?.((down) => {
      if (down)
        litAtKeyDown.current = litForVerbs({
          drafts: () => waitingIds(approvals.$approvals.get()),
        });
      $pressing.set(down);
      document.documentElement.toggleAttribute("data-pressing", down);
    });
    return () => {
      off?.();
      document.documentElement.removeAttribute("data-pressing");
    };
  }, [approvals]);
  useEffect(() => followCapsuleHolds(window.atlas.compose), []);
  useEffect(() => {
    window.atlas.compose.takesKey(takesKey);
    return () => window.atlas.compose.takesKey(false);
  }, [takesKey]);
}
