// What marks a Comeback's reply in its chat
// (docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md): above its first
// message a hairline divider saying Atlas came back and when, its day and time on any day, then
// the Open item it is watching, in the item's words; under its last message when Atlas looks
// next, while that look is ahead. No page shows an Open item yet, so the item is words, not a link.
import { Icon } from "../../components/icon";
import { nextWhenOf, pastWhenOf } from "../../lib/time";
import { useNow } from "../../lib/use-now";
import { cap } from "../../lib/words";
import type { Comeback } from "../../store/chat";

/** Each time said here moves on with the clock: "Today" becomes "Yesterday", a look passes. */
const MINUTE = 60_000;

export function ComebackHead({ comeback }: { comeback: Comeback }) {
  const now = useNow(MINUTE);
  return (
    <>
      <div className="mt-3.5 mb-1.5 flex items-center gap-3 text-faint text-ink-3">
        <span aria-hidden="true" className="h-px flex-1 bg-hair" />
        <p className="m-0 inline-flex items-center gap-1.5">
          <Icon name="repeat" size="xs" />
          Atlas came back · {cap(pastWhenOf(comeback.at, new Date(now)))}
        </p>
        <span aria-hidden="true" className="h-px flex-1 bg-hair" />
      </div>
      <p className="fade-end m-0 -mb-1 pl-1 text-faint text-ink-3">Watching: {comeback.watching}</p>
    </>
  );
}

export function NextLook({ at }: { at: number | null }) {
  const now = useNow(MINUTE);
  if (at === null || at <= now) return null;
  return (
    <p className="m-0 -mt-1 pl-1 text-faint text-ink-3">
      Next look {nextWhenOf(at, new Date(now))}
    </p>
  );
}
