// The window everyday drafts are sent from together: who each reaches and what it is about, a tick
// to leave it out, and one key that says how many go.
import { useState } from "react";
import { Modal } from "../../components/modal";
import { Button } from "../../components/ui/button";
import type { ApprovalCard } from "../../../contract/generated";
import type { CardPart } from "../../store/chat";
import { useKeysWait } from "../../store/reach";
import { CardRowMark } from "../approvals/app-logo";
import { FaceStack, reachedBy } from "../approvals/card-people";

/** Who it reaches, every address in sight, and what it says it is about. */
function reachAndAbout({ body, summary }: ApprovalCard): { to: string; about: string } {
  if (body.kind === "email.send") {
    const { to, cc, bcc, subject, body: words } = body.email;
    return { to: [...to, ...cc, ...bcc].join(", "), about: subject.trim() || words };
  }
  if (body.kind === "slack.send")
    return { to: body.slack.destination.label, about: body.slack.text };
  return { to: summary, about: "" };
}

export function SendDrafts({
  title,
  drafts,
  onSend,
  onClose,
}: {
  title: string;
  /** Those that can go now, of the ones the window was opened for. */
  drafts: readonly CardPart[];
  onSend: (cards: readonly ApprovalCard[]) => void;
  onClose: () => void;
}) {
  const [leftOut, setLeftOut] = useState<ReadonlySet<string>>(new Set());
  const unreachable = useKeysWait();
  const going = drafts.map((part) => part.card).filter((card) => !leftOut.has(card.id));
  const toggle = (id: string) =>
    setLeftOut((was) => new Set(was.has(id) ? [...was].filter((one) => one !== id) : [...was, id]));
  return (
    <Modal
      title={title}
      onClose={onClose}
      foot={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
            keepWidth
            disabled={going.length === 0 || unreachable}
            onClick={() => onSend(going)}
          >
            Send {going.length}
          </Button>
        </>
      }
    >
      <ul className="-mx-2 my-0 flex list-none flex-col p-0">
        {drafts.map(({ card }) => {
          const { to, about } = reachAndAbout(card);
          const faces = reachedBy(card);
          return (
            <li key={card.id}>
              <label
                data-left-out={leftOut.has(card.id) ? "" : undefined}
                className="flex min-h-12 cursor-pointer items-center gap-3 rounded-[10px] px-2 py-2 transition-colors hover:bg-paper data-[left-out]:text-ink-3"
              >
                <input
                  type="checkbox"
                  className="size-4 flex-none"
                  checked={!leftOut.has(card.id)}
                  aria-label={`Send to ${to}`}
                  onChange={() => toggle(card.id)}
                />
                <span className="flex w-8 flex-none justify-center">
                  {faces.length > 0 ? (
                    <FaceStack addresses={faces.slice(0, 1)} size="m" />
                  ) : (
                    <CardRowMark card={card} />
                  )}
                </span>
                <span className="flex min-w-0 flex-1 flex-col">
                  <span className="font-medium [overflow-wrap:anywhere]">{to}</span>
                  <span className="line-clamp-2 text-meta text-ink-3">{about}</span>
                </span>
              </label>
            </li>
          );
        })}
      </ul>
    </Modal>
  );
}
