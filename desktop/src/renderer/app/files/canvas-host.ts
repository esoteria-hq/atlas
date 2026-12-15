// What a Canvas may do where it is open: name the part the user picked, and send a reply's words.
import { createContext, useContext } from "react";
import { type HostMessage, PICKED_MOST, REPLY_MOST } from "../../../canvas/kit/host";
import type {
  CanvasSelection,
  CanvasSourceView,
  CanvasView,
  ReviewComment,
} from "../../../contract/generated";
import { isRecord } from "../../../shared/narrow";

export interface CanvasLinkedRoutine {
  id: string;
  name: string;
  enabled: boolean;
  schedule?: string | null;
  last_run_at?: number | null;
  last_updated_at?: number | null;
}

export type CanvasHostMessage =
  | HostMessage
  | { readonly kind: "run_routine"; readonly routineId: string; readonly label: string }
  | {
      readonly kind: "propose_action";
      readonly label: string;
      readonly action: string;
      readonly prompt: string;
      readonly summary?: string;
    }
  | { readonly kind: "scroll"; readonly y: number };

export interface CanvasFrom {
  fileId: string;
  session: string | null;
}

export interface CanvasHost {
  pick?: (selection: CanvasSelection) => void;
  reply(text: string, from: CanvasFrom): void;
  applyComments?: (summary: string, comments: ReviewComment[]) => boolean;
}

/** The host outside a chat or Make: a reply opens the Canvas's chat with its words, unsent. */
export function defaultCanvasHost({
  unsentIn,
  put,
  openChat,
}: {
  unsentIn: (session: string) => string;
  put: (session: string, text: string) => void;
  openChat: (session: string) => void;
}): CanvasHost {
  return {
    reply(text, { session }) {
      if (!session) return;
      if (!unsentIn(session).trim()) put(session, text);
      openChat(session);
    },
  };
}

export const CanvasHostContext = createContext<CanvasHost | null>(null);

export const useCanvasHost = (): CanvasHost | null => useContext(CanvasHostContext);

const ALLOWED_LINK_PROTOCOLS = new Set(["http:", "https:", "mailto:"]);
const ROUTINE_ID_MOST = 200;
const LABEL_MOST = 120;
const PROMPT_MOST = 2000;
const SUMMARY_MOST = 300;

function validExternalLink(raw: unknown): string | null {
  if (typeof raw !== "string") return null;
  try {
    const parsed = new URL(raw);
    return ALLOWED_LINK_PROTOCOLS.has(parsed.protocol) ? parsed.href : null;
  } catch {
    return null;
  }
}

function boundedText(raw: unknown, max: number): string | null {
  if (typeof raw !== "string") return null;
  const trimmed = raw.trim();
  return trimmed ? trimmed.slice(0, max) : null;
}

export function frameSaid(data: unknown): CanvasHostMessage | null {
  const said = isRecord(data) ? data["atlasCanvas"] : undefined;
  if (!isRecord(said)) return null;
  if (said["kind"] === "open_link") {
    const url = validExternalLink(said["url"]);
    return url ? { kind: "open_link", url } : null;
  }
  if (said["kind"] === "run_routine") {
    const routineId = boundedText(said["routineId"], ROUTINE_ID_MOST);
    const label = boundedText(said["label"], LABEL_MOST);
    return routineId && label ? { kind: "run_routine", routineId, label } : null;
  }
  if (said["kind"] === "propose_action") {
    const label = boundedText(said["label"], LABEL_MOST);
    const action = boundedText(said["action"], LABEL_MOST);
    const prompt = boundedText(said["prompt"], PROMPT_MOST);
    if (!label || !action || !prompt) return null;
    const summary = boundedText(said["summary"], SUMMARY_MOST);
    return {
      kind: "propose_action",
      label,
      action,
      prompt,
      ...(summary ? { summary } : {}),
    };
  }
  if (said["kind"] === "scroll") {
    const y = said["y"];
    return typeof y === "number" && Number.isFinite(y) && y >= 0 ? { kind: "scroll", y } : null;
  }
  const text = typeof said["text"] === "string" ? said["text"] : "";
  if (said["kind"] === "reply" && text.trim())
    return { kind: "reply", text: text.slice(0, REPLY_MOST) };
  const { at, block, row } = said;
  if (said["kind"] !== "selection" || typeof at !== "string" || !/^\d+:\d+$/.test(at)) return null;
  return {
    kind: "selection",
    at,
    block: typeof block === "string" && block ? block.slice(0, 60) : "Block",
    row: typeof row === "number" && Number.isInteger(row) && row >= 0 ? row : null,
    text: text.slice(0, PICKED_MOST),
  };
}

function parseLinkedRoutine(raw: unknown): CanvasLinkedRoutine | null {
  if (!isRecord(raw)) return null;
  const id = boundedText(raw["id"], ROUTINE_ID_MOST);
  const name = boundedText(raw["name"], LABEL_MOST);
  const enabled = raw["enabled"];
  if (!id || !name || typeof enabled !== "boolean") return null;
  const schedule = raw["schedule"];
  const lastRunAt = raw["last_run_at"];
  const lastUpdatedAt = raw["last_updated_at"];
  return {
    id,
    name,
    enabled,
    ...(typeof schedule === "string" || schedule === null ? { schedule } : {}),
    ...(typeof lastRunAt === "number" || lastRunAt === null ? { last_run_at: lastRunAt } : {}),
    ...(typeof lastUpdatedAt === "number" || lastUpdatedAt === null
      ? { last_updated_at: lastUpdatedAt }
      : {}),
  };
}

/** Extracts Canvas-Routine lineage fields until the generated wire contract adds them. */
export function canvasRoutineMeta(canvas: CanvasView): {
  linkedRoutines: readonly CanvasLinkedRoutine[];
  updatedByRoutine: CanvasLinkedRoutine | null;
} {
  const rawLinked: unknown = Reflect.get(canvas, "linked_routines");
  const linkedRoutines = Array.isArray(rawLinked)
    ? rawLinked.map(parseLinkedRoutine).filter((item): item is CanvasLinkedRoutine => item !== null)
    : [];
  const rawUpdated: unknown = Reflect.get(canvas, "updated_by_routine");
  const updatedByRoutine = parseLinkedRoutine(rawUpdated);
  return { linkedRoutines, updatedByRoutine };
}

function routineSourcesOf(sources: readonly CanvasSourceView[] | undefined): CanvasSourceView[] {
  return (sources ?? []).filter((source) => source.kind === "routine");
}

export function updateKeyOf(canvas: CanvasView): string {
  const slots = routineSourcesOf(canvas.sources).map((source) => [
    source.id,
    source.as_of ?? null,
    source.value,
  ]);
  return `${canvas.file_id}:${canvas.version}:${JSON.stringify(slots)}`;
}

export function hasNewerUpdate(displayed: CanvasView, incoming: CanvasView): boolean {
  if (incoming.canvas_id !== displayed.canvas_id) return false;
  if (incoming.version > displayed.version) return true;
  if (incoming.version < displayed.version) return false;
  const prevRoutine = routineSourcesOf(displayed.sources);
  const nextRoutine = routineSourcesOf(incoming.sources);
  if (prevRoutine.length !== nextRoutine.length) return true;
  return nextRoutine.some((next) => {
    const prev = prevRoutine.find((item) => item.id === next.id);
    if (!prev) return true;
    if ((next.as_of ?? null) !== (prev.as_of ?? null)) return true;
    return JSON.stringify(next.value) !== JSON.stringify(prev.value);
  });
}
