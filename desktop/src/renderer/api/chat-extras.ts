// Old Atlas's chat pieces the engine backs one by one (old Atlas apps/desktop/src/renderer/views/
// atlas/AskSession.tsx, AskFiles.tsx, Shell.tsx's session rows): files sent with a message and a
// session's working and needs-you marks. Which of them this Atlas backs is the engine's to say
// (`chatExtras`); each stays hidden until it does, so no key does nothing.
import { useQuery } from "@tanstack/react-query";
import { useOutOfDate } from "../components/out-of-date";
import { kept } from "./page-copy";
import { useSources } from "./sources";

export type ChatExtra = "messageFiles" | "marks";

/** Which pieces this Atlas backs. */
export type ChatExtras = Readonly<Record<ChatExtra, boolean>>;

/** An Atlas that backs none: what the window shows until the engine answers. */
export const NO_EXTRAS: ChatExtras = {
  messageFiles: false,
  marks: false,
};

/** A session Atlas is working in, or one that waits on the rep. */
export type SessionMark = "working" | "needsYou";

export const EXTRAS_KEY = ["chat-extras"] as const;
export const MARKS_KEY = ["chat-extras", "marks"] as const;
/** How often the marks are read while shown. */
export const MARKS_EVERY_MS = 3_000;

export function useChatExtras(): ChatExtras {
  const sources = useSources();
  return useQuery({ queryKey: EXTRAS_KEY, queryFn: () => sources.chatExtras() }).data ?? NO_EXTRAS;
}

/** Read again every few seconds while shown: a session's marks change on their own, as the
 * meeting page's state does. Kept (ESO-484): the rail says a chat waits on the user before Atlas
 * answers. */
export function useSessionMarks(): {
  marks: Record<string, SessionMark> | null;
  /** The marks' reads have kept failing, so they may be out of date. */
  outOfDate: boolean;
} {
  const sources = useSources();
  const on = useChatExtras().marks;
  const read = useQuery({
    queryKey: MARKS_KEY,
    queryFn: () => sources.sessionMarks(),
    enabled: on,
    ...kept,
    refetchInterval: on ? MARKS_EVERY_MS : false,
  });
  const outOfDate = useOutOfDate([read]);
  return { marks: on ? (read.data ?? {}) : null, outOfDate: on && outOfDate };
}
