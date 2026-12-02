// Settings → Account's Atlas mailboxes: each mailbox Atlas bought for the rep, how it stands and
// when it ends (moved on once the rep renews them), the soonest first ("sam@reachacme.com ·
// Getting ready", "Ends November 9, 2026"); one past its end unrenewed is ending, then ended.
// Hidden while the rep has none, or where this Atlas keeps none; a read that fails says so.
import type { AtlasMailboxState } from "../../../contract/generated";
import { useAtlasMailboxes } from "../../api/atlas-mailboxes";
import { fullDateOf } from "../../lib/time";
import { Button } from "../../components/ui/button";
import { CARD, Group } from "./settings-parts";

/** How each mailbox stands, in the rep's words. */
const STATE_WORDS: Readonly<Record<AtlasMailboxState, string>> = {
  ordered: "Getting ready",
  ready: "Ready to send",
  ending: "Ending",
  ended: "Ended",
};

export function AtlasMailboxesSection() {
  const read = useAtlasMailboxes();
  const mailboxes = read.data;
  if (read.isPending || (mailboxes !== undefined && !mailboxes?.length)) return null;
  return (
    <Group title="Atlas mailboxes" anchor="atlas-mailboxes">
      {!mailboxes ? (
        <div className="flex flex-col items-start gap-2">
          <p className="m-0 text-faint text-ink-3">
            Atlas can't read your Atlas mailboxes right now, so it shows none.
          </p>
          <Button size="sm" disabled={read.isFetching} onClick={() => void read.refetch()}>
            Try again
          </Button>
        </div>
      ) : (
        <ul
          className={`${CARD} m-0 flex list-none flex-col px-5 py-2 [&>li+li]:border-t [&>li+li]:border-hair-2`}
        >
          {mailboxes.map((mailbox) => (
            <li
              key={mailbox.address}
              className="flex items-baseline justify-between gap-3 py-2 text-meta text-ink-2"
            >
              <span className="min-w-0 truncate">{`${mailbox.address} · ${STATE_WORDS[mailbox.state]}`}</span>
              <span className="flex-none text-faint text-ink-3">
                {mailbox.state === "ended"
                  ? "Ended"
                  : mailbox.state === "ending"
                    ? "End date"
                    : "Ends"}{" "}
                {fullDateOf(mailbox.ends_at * 1000)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Group>
  );
}
