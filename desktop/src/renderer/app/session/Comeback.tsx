// What marks a Comeback's reply in its chat: a divider above it, and when Atlas looks next under it
// (docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md).
import { Icon } from "../../components/icon";
import { useRepZone } from "../../api/settings";
import { nextWhenOf, pastWhenOf } from "../../lib/time";
import { useNow } from "../../lib/use-now";
import { cap } from "../../lib/words";
import type { Comeback } from "../../store/chat";

const MINUTE = 60_000;

export function ComebackHead({ comeback }: { comeback: Comeback }) {
  const now = useNow(MINUTE);
  const zone = useRepZone();
  return (
    <>
      <div className="mt-3.5 mb-1.5 flex items-center gap-3 text-faint text-ink-3">
        <span aria-hidden="true" className="h-px flex-1 bg-hair" />
        <p className="m-0 inline-flex items-center gap-1.5">
          <Icon name="repeat" size="xs" />
          Atlas came back · {cap(pastWhenOf(comeback.at, new Date(now), zone))}
        </p>
        <span aria-hidden="true" className="h-px flex-1 bg-hair" />
      </div>
      <p className="truncate m-0 -mb-1 pl-1 text-faint text-ink-3">Watching: {comeback.watching}</p>
    </>
  );
}

export function NextLook({ at }: { at: number | null }) {
  const now = useNow(MINUTE);
  const zone = useRepZone();
  if (at === null || at <= now) return null;
  return (
    <p className="m-0 -mt-1 pl-1 text-faint text-ink-3">
      Next look {nextWhenOf(at, new Date(now), zone)}
    </p>
  );
}
