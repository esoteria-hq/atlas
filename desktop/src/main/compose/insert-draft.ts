import { plainText } from "../../shared/plain-text";
import { deliver, deliveredView } from "../dictate/deliver";
import type { ComposePorts } from "./ports";
import type { Answer, Working } from "./press-phase";
import type { MessageCompletePayload } from "../../contract/generated";
import { toTypeOf } from "./engine-fields";

/** Control cards and read-only replies must never offer insertion. */
export function draftOffer(
  ports: ComposePorts,
  working: Working,
  done: MessageCompletePayload,
  text: string,
  owner: string | null,
): Pick<Answer, "insertable" | "edit"> {
  const insertable =
    text !== "" &&
    working.drafted.length === 0 &&
    working.connect === undefined &&
    !done.acted &&
    !done.checked_in &&
    working.destination !== "none" &&
    (ports.writing ? !!owner && toTypeOf(done) === true : toTypeOf(done) !== false);
  const edit =
    insertable && ports.writing && owner
      ? { id: ports.newPressId(), owner, replace: working.destination === "replace" }
      : undefined;
  return { insertable, edit };
}

/** Mac has its own result view. Elsewhere a failed delivery reopens this answer with a notice. */
export async function insertDraft(
  ports: ComposePorts,
  answer: Answer,
  target: string | null,
  current: () => boolean,
): Promise<string | null> {
  const text = plainText(answer.text);
  if (ports.writing) {
    if (target && answer.edit)
      await ports.writing.draft(
        answer.edit.owner,
        target,
        text,
        answer.app ?? "",
        answer.edit.replace,
      );
    return null;
  }
  const result = await deliver({
    text,
    appAtStart: answer.app,
    helper: ports.helper,
    clipboard: ports.clipboard,
    paste: ports.pasteKey,
    target,
    active: current,
  });
  if (!current() || !result) return null;
  if (result.outcome === null) return result.notice;
  const where = answer.app ? ` in ${answer.app}` : "";
  ports.beat("compose.typed", answer.turn?.session_id ?? null, `${result.outcome}${where}`);
  ports.capsule.cue(result.outcome === "left_on_clipboard" ? "clipboard" : "success");
  ports.capsule.show(deliveredView(result, ports.pasteKey));
  return null;
}
