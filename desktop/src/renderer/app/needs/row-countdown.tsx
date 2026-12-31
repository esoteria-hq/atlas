// What counts down on a row of Needs you before it goes, with its Undo: the user's answer to its
// question, or one of its cards sent on its own.
import { useStore } from "@nanostores/react";
import type { ReactNode } from "react";
import type { Need } from "../../api/needs";
import { UndoBar } from "../../components/say";
import { $heard, pressUndoMs, undoFor, undoHeard } from "../../store/voice";
import type { AskedRow } from "./asked-row";
import { useNoted } from "./flown";

/** The row's countdown, or null when nothing on it is waiting to go. */
export function useRowCountdown(need: Need, { held, undo }: AskedRow["held"]): ReactNode | null {
  const heard = useStore($heard);
  const noted = useNoted();
  if (held)
    return (
      <UndoBar said={null} doing="Answering" at={held.at} wait={pressUndoMs()} onUndo={undo} />
    );
  // One card's own Send, still taken back here once others joined it in a group.
  const parts = need.from === "approval" ? (need.group ?? [need.part]) : [];
  const sending = parts
    .map((part) => heard[part.card.id])
    .find((each) => each?.pressed && each.verb === "approve" && undoFor(each) > 0 && !noted(each));
  if (!sending) return null;
  return (
    <UndoBar
      said={null}
      doing={parts.length > 1 ? `Sending 1 of ${parts.length}` : "Sending"}
      at={sending.at}
      wait={undoFor(sending)}
      onUndo={() => undoHeard(sending.target)}
    />
  );
}
