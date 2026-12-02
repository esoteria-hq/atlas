// Atlas's own Canvas on Make's opened piece (FIX-SPEC-R6 S34; amends S13): the Canvas child that
// Make's `PieceView` takes as `canvas`. It is worked as beside a chat: Point at a part names the
// part for the next words (Make pins it to its box with the Composer's chip and sends it as
// `canvas_selection` to the piece's chat), and a reply key's words go to the piece's chat by
// Make's own send, whose outcome is S14's `Changing it.`. Make owns the box and the send; this
// file owns only the frame and its host.
import type { CanvasSelection } from "../../../contract/generated";
import type { OpenFile } from "../../api/files";
import { CanvasHostContext } from "./canvas-host";
import { CanvasFrame } from "./CanvasFrame";

export function PieceCanvas({
  file,
  onPick,
  onReply,
}: {
  file: OpenFile;
  /** The part the user pointed at, for Make's box to pin until the next words go. */
  onPick: (selection: CanvasSelection) => void;
  /** A reply key's words, for Make to send to the piece's chat. */
  onReply: (text: string) => void;
}) {
  return (
    <CanvasHostContext value={{ pick: onPick, reply: (text) => onReply(text) }}>
      <CanvasFrame file={file} />
    </CanvasHostContext>
  );
}
