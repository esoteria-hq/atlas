// Borderless single-line collapsible whisper for bot-to-bot SendToTeammate handoffs.
import { useState } from "react";
import type { MessageHandoffView } from "../../../contract/generated";
import { useTeammates } from "../../api/teammates";
import { Icon } from "../../components/icon";
import { usePlace } from "../../components/long-list";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";

function oneLineSnippet(text: string): string {
  const collapsed = text.replace(/\s+/g, " ").trim();
  if (collapsed.length <= 72) return collapsed;
  return `${collapsed.slice(0, 71).trimEnd()}…`;
}

export function HandoffWhisper({
  messageId,
  handoff,
  text,
}: {
  messageId: string;
  handoff: MessageHandoffView;
  text: string;
}) {
  const [open, setOpen] = useState(false);
  const navigator = useNavigator();
  const { data: teammates = [] } = useTeammates({ includeHidden: true });
  const place = usePlace();
  const incoming = handoff.direction === "incoming";
  const peerId = incoming ? handoff.from_teammate_id : handoff.to_teammate_id;
  const peerName = incoming ? handoff.from_teammate_name : handoff.to_teammate_name;
  const peer = teammates.find((member) => member.id === peerId);
  const subject = handoff.title.trim() || oneLineSnippet(text);

  return (
    <article
      data-role="handoff"
      data-handoff-direction={handoff.direction}
      data-message={messageId}
      {...place}
      className="flex min-w-0 flex-col gap-1 py-0.5"
    >
      <button
        type="button"
        data-raw="row"
        aria-expanded={open}
        onClick={() => setOpen((was) => !was)}
        className="group/handoff inline-flex max-w-full items-center gap-1.5 self-start text-left text-faint text-ink-3 transition-colors outline-none hover:text-ink focus-visible:ring-2 focus-visible:ring-grow-line"
      >
        <span aria-hidden="true" className="flex-none text-ink-3">
          {incoming ? "←" : "→"}
        </span>
        <span className="min-w-0 truncate">
          {incoming ? (
            <>
              <span className="font-medium text-ink-2">{peerName}</span>
              {subject ? ` · ${subject}` : " sent a handoff"}
            </>
          ) : (
            <>
              Asked <span className="font-medium text-ink-2">{peerName}</span>
              {subject ? ` · ${subject}` : ""}
            </>
          )}
        </span>
        <Icon
          name={open ? "down" : "chev"}
          size="xs"
          className={cn("flex-none text-ink-4 transition-transform", open && "text-ink-3")}
        />
      </button>
      {open && (
        <div
          data-handoff-body=""
          className="ml-2 flex flex-col gap-2 border-l-2 border-hair-2 pl-3 text-meta text-ink-2"
        >
          <p className="m-0 whitespace-pre-wrap [overflow-wrap:anywhere]">{text.trim()}</p>
          {peer && (
            <button
              type="button"
              data-raw="row"
              onClick={() => navigator.go("session", { id: peer.session_id })}
              className="self-start text-faint font-medium text-ink-3 underline decoration-hair-2 underline-offset-[3px] hover:text-ink"
            >
              Open {peer.name} →
            </button>
          )}
        </div>
      )}
    </article>
  );
}
