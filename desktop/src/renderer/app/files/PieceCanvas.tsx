// Atlas's own Canvas on Make's opened piece: the frame and its host; Make owns the box and send.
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
  onPick: (selection: CanvasSelection) => void;
  onReply: (text: string) => void;
}) {
  return (
    <CanvasHostContext value={{ pick: onPick, reply: (text) => onReply(text) }}>
      <CanvasFrame file={file} />
    </CanvasHostContext>
  );
}
