// Atlas's window hearing the rep's Compose words through the bridge (heard.ts), and telling main
// whether the screen showing takes the key. A takeover doesn't (onboarding, permissions, signed
// out), nor the Screen while the rep has taken over the cloud computer, where they may be signing
// in: there a press works as over any other app. Words that go into a new chat open it on top of
// the page, so Back returns there.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { useEffect, useRef } from "react";
import { after } from "../../lib/timers";
import { useEngine } from "../../api/engine-context";
import { useApprovals, waitingIds } from "../../store/approvals";
import { useNavigator } from "../../store/nav";
import { useScreenStore } from "../../store/screen";
import { useChatStores } from "../session/chat-context";
import { startSession } from "../session/start-session";
import { heardInAtlas, litForVerbs } from "./heard";
import { sectionLabel } from "./nav";
import { pageName, useShellMeta } from "./screen-meta";

/** What the capsule last printed for words said over the window ("This one needs a click."):
 * the spoken path's only feedback, so the window says it too, once, for a screen reader (R28). */
export const $heardNotice = atom<{ notice: string; at: number } | null>(null);

/** The Compose key is down over this window (FIX-SPEC-PILL P12): the page's root carries
 * `data-pressing` meanwhile, and the lit card's dots go to full and hold (paper.css). */
export const $pressing = atom(false);

/** How long a notice stays in the status region: long enough to be read once, then it goes, so
 * nothing stale is found there later (VERIFY-FIX-R205). */
export const HEARD_NOTICE_MS = 10_000;

/** While main says the capsule holds the Compose words (questions stand there), the page's root
 * carries `data-capsule-holds`, and paper.css hides its say lines in place (P-R199 c). Returns the
 * unsubscribe, which clears the mark. */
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

/** The capsule's outcome, also written to the window's status region for `HEARD_NOTICE_MS`. */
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
  // F1: the card lit for verbs as the Compose key last went down over the window; undefined
  // until the window is told of a press.
  const litAtKeyDown = useRef<string | null | undefined>(undefined);
  useEffect(() => {
    page.current = name;
    takes.current = takesKey;
  });
  useEffect(
    () =>
      window.atlas.compose.onHeard(async (hearing) =>
        // Main hands over no words while the screen doesn't take the key; any that come anyway
        // are left to it, so nothing opens over a takeover.
        !takes.current
          ? { kind: "unhandled" }
          : heardInAtlas(hearing, {
              read: (asked) => engine.request("compose.app_act", asked),
              drafts: () => waitingIds(approvals.$approvals.get()),
              page: () => page.current,
              litAtKeyDown: () => litAtKeyDown.current,
              // Not reached, the words are left to an ordinary press, with no toast here.
              newChat: (words, onScreen) =>
                chat.$chat.get().connection === "open" &&
                startSession(chat, navigator, words, { onScreen }),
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
