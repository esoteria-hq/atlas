// A Canvas in the side pane (.scratch/files-and-documents/issues/16 and 17): its newest version,
// read again while it is open so a follow-up's or a routine's rewrite replaces it, drawn
// by the kit in a sealed frame (main/canvas-frames.ts) in the app's theme. The frame's sandbox
// lets its scripts run without Atlas's window, socket or `window.atlas`, and its page loads
// nothing from anywhere; what the Canvas says back (a reply, a picked place) arrives as a message
// from this frame alone. The frame is drawn ahead or kept a while after (kept-canvas-frames.tsx),
// and a page's outline stands in until it has drawn.
import { useQuery } from "@tanstack/react-query";
import { use, useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { appTheme } from "../../lib/app-theme";
import { cn } from "../../lib/utils";
import type { OpenFile } from "../../api/files";
import { useSources } from "../../api/sources";
import { ReadFailed } from "../../components/page";
import { Button } from "../../components/ui/button";
import type { CanvasView } from "../../../contract/generated";
import { frameSaid, useCanvasHost } from "./canvas-host";
import { LiveBar, useLiveSources } from "./canvas-live";
import { canvasQuery, type Drawing, useCanvasFrames } from "./kept-canvas-frames";
import { PaneTools } from "../side-pane/pane-tools";

/** How often an open Canvas is read again for a newer version. */
export const FOLLOW_MS = 15_000;

export function CanvasFrame({ file }: { file: OpenFile }) {
  const sources = useSources();
  const frames = useCanvasFrames();
  const theme = appTheme();
  // A follow-up or a routine writes a new version while it is open; the pane follows it.
  const canvas = useQuery({
    ...canvasQuery(sources, file.id),
    refetchInterval: (query) => (query.state.status === "error" ? false : FOLLOW_MS),
  });
  const shown = canvas.data;
  // The frame drawn ahead when there is one (kept-canvas-frames.tsx), shown in the pane's first
  // render; else a new one.
  const drawn = useQuery({
    queryKey: ["canvas-drawing", shown?.canvas_id, shown?.file_id, theme],
    queryFn: () => (shown ? frames.draw(shown, theme) : null),
    initialData: () => (shown ? frames.drawn(shown, theme) : undefined),
    enabled: shown !== undefined && shown !== null,
    staleTime: Infinity,
    gcTime: 0,
    // A frame is the window's own object, never copied.
    structuralSharing: false,
  });
  if (canvas.isError)
    return (
      <ReadFailed
        what="this Canvas"
        onRetry={() => void canvas.refetch()}
        busy={canvas.isFetching}
      />
    );
  if (drawn.isError)
    return (
      <p role="alert" className="m-0 text-meta text-ink-2">
        This Canvas can&apos;t be shown right now.
      </p>
    );
  if (shown === null)
    return (
      <p role="status" className="m-0 text-meta text-ink-3">
        This Canvas isn&apos;t kept any more.
      </p>
    );
  const drawing = drawn.data;
  if (!shown || !drawing) return <Outline />;
  // Each version's frame starts afresh: a new version's frame isn't picking.
  // The chat the Canvas was asked in, where a reply goes outside a chat (S34).
  const session = file.madeBy && "askSession" in file.madeBy ? file.madeBy.askSession : null;
  return (
    <Framed
      key={`${drawing.fileId}/${drawing.theme}`}
      drawing={drawing}
      canvas={shown}
      session={session}
    />
  );
}

/** A page's outline, where the Canvas will be, until its frame has drawn (a page
 * skeleton). */
function Outline({ over = false }: { over?: boolean }) {
  return (
    <div
      role="status"
      aria-label="Opening the Canvas"
      aria-busy="true"
      className={cn(
        "flex flex-col gap-3.5 bg-paper-2 px-sheet py-6",
        over ? "absolute inset-0" : "min-h-[70vh] flex-1",
      )}
    >
      <i className="h-6 w-[46%] rounded-[7px] bg-paper-3" />
      <i className="h-3.5 w-[78%] rounded-[7px] bg-paper-3" />
      <i className="h-3.5 w-[64%] rounded-[7px] bg-paper-3" />
      <i className="mt-4 h-28 rounded-[7px] bg-paper-3" />
      <i className="h-3.5 rounded-[7px] bg-paper-3" />
      <i className="h-3.5 w-[86%] rounded-[7px] bg-paper-3" />
    </div>
  );
}

/** The least time between two replies a Canvas sends into the chat: longer than the 5 s a click's
 * activation lasts in Chromium (kActivationLifespan), which a reply doesn't use up. */
const REPLY_EVERY_MS = 6_000;

/** The frame, and beside a chat, Point at a part: the next click on the Canvas names that part
 * for the user's next message instead of acting. A reply goes only from the user's own click in
 * the frame: the window is activated (Chromium activates a frame's ancestors on a click in it)
 * while the frame holds focus, so a key typed in the chat box lends it nothing; and at most one
 * per click's activation (`REPLY_EVERY_MS`), so one click sends one. */
function Framed({
  drawing,
  canvas,
  session,
}: {
  drawing: Drawing;
  canvas: CanvasView;
  session: string | null;
}) {
  const { file_id: fileId } = canvas;
  const host = useCanvasHost();
  const tools = use(PaneTools);
  const frames = useCanvasFrames();
  const slot = useRef<HTMLDivElement>(null);
  const frame = { current: drawing.frame };
  const live = useLiveSources(useSources(), canvas, frame);
  const loaded = useSyncExternalStore(
    (heard) => frames.onLoad(drawing, heard),
    () => frames.loaded(drawing),
  );
  // Moved in before paint and out before its place goes, so its page is never lost.
  useLayoutEffect(() => {
    const into = slot.current;
    if (into === null) return;
    frames.show(drawing, into);
    return () => frames.hide(drawing);
  }, [frames, drawing]);
  const { tell } = live;
  useEffect(
    () => frames.onLoad(drawing, () => tell(drawing.frame.contentWindow)),
    [frames, drawing, tell],
  );
  const [picking, setPicking] = useState(false);
  const pickingNow = useRef(false);
  const lastReply = useRef(-Infinity);
  useEffect(() => {
    const heard = (event: MessageEvent<unknown>) => {
      if (event.source === null || event.source !== drawing.frame.contentWindow) return;
      const said = frameSaid(event.data);
      if (said === null || host === null) return;
      if (said.kind === "reply") {
        const clicked =
          navigator.userActivation?.isActive === true && document.activeElement === drawing.frame;
        if (!clicked || performance.now() - lastReply.current < REPLY_EVERY_MS) return;
        lastReply.current = performance.now();
        host.reply(said.text, { fileId, session });
      } else if (pickingNow.current && host.pick) {
        pickingNow.current = false;
        setPicking(false);
        const { at, block, row, text } = said;
        host.pick({ file_id: fileId, at, block, row, text });
      }
    };
    window.addEventListener("message", heard);
    return () => window.removeEventListener("message", heard);
  }, [host, fileId, drawing, session]);
  const pick = () => {
    const on = !picking;
    pickingNow.current = on;
    setPicking(on);
    drawing.frame.contentWindow?.postMessage({ atlasCanvas: { kind: "pick", on } }, "*");
  };
  const pointKey = (
    <Button variant="quiet" size="sm" aria-pressed={picking} onClick={pick}>
      Point at a part
    </Button>
  );
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2">
      {live.hasSources && (
        <LiveBar live={live.live} reading={live.reading} refresh={live.refresh} />
      )}
      {/* In the side pane Point at a part sits in its top bar, so the Canvas keeps the pane. */}
      {host?.pick &&
        (tools ? (
          createPortal(pointKey, tools)
        ) : (
          <div className="flex items-center gap-2">{pointKey}</div>
        ))}
      {host?.pick && picking && (
        <span role="status" className={cn("text-faint text-ink-3", tools && "px-sheet pt-2.5")}>
          Click the part to change, then say what to change.
        </span>
      )}
      {/* The frame itself is moved in (kept-canvas-frames.tsx), hidden until its page draws. */}
      <div
        ref={slot}
        className={cn("relative flex min-h-0 flex-1 flex-col", !loaded && "[&_iframe]:opacity-0")}
      >
        {!loaded && <Outline over />}
      </div>
    </div>
  );
}
