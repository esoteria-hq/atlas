// Old Atlas's chat pieces the engine backs one by one, each hidden until the engine says it backs
// it.
import { useQuery } from "@tanstack/react-query";
import { useOutOfDate } from "../components/out-of-date";
import { useReachNow } from "../store/reach";
import { useChatApi } from "./chat-engine";
import { kept } from "./page-copy";

export type ChatExtra = "messageFiles" | "marks";

export type ChatExtras = Readonly<Record<ChatExtra, boolean>>;

/** An Atlas that backs none: what the window shows until the engine answers. */
export const NO_EXTRAS: ChatExtras = {
  messageFiles: false,
  marks: false,
};

/** A session Atlas is working in, or one that waits on the user. */
export type ChatSessionMark = "working" | "needsYou";

export const EXTRAS_KEY = ["chat-extras"] as const;
export const MARKS_KEY = ["chat-extras", "marks"] as const;
export const MARKS_EVERY_MS = 3_000;

export function useChatExtras(): ChatExtras {
  const api = useChatApi();
  return useQuery({ queryKey: EXTRAS_KEY, queryFn: () => api.chatExtras() }).data ?? NO_EXTRAS;
}

/** Read again every few seconds while shown: a session's marks change on their own, as the
 * meeting page's state does. Kept in the page copy, so a new window's rail says a chat waits on
 * the user before Atlas answers. */
export function useSessionMarks(): {
  marks: Record<string, ChatSessionMark> | null;
  /** True until chatExtras has answered whether the engine serves session.marks. */
  pending: boolean;
  /** The marks' reads have kept failing, so they may be out of date. */
  outOfDate: boolean;
} {
  const api = useChatApi();
  const open = useReachNow() === "open";
  const extras = useQuery({ queryKey: EXTRAS_KEY, queryFn: () => api.chatExtras(), enabled: open });
  const on = (extras.data ?? NO_EXTRAS).marks;
  const read = useQuery({
    queryKey: MARKS_KEY,
    queryFn: () => api.sessionMarks(),
    enabled: on && open,
    ...kept,
    refetchInterval: on && open ? MARKS_EVERY_MS : false,
  });
  const outOfDate = useOutOfDate([read]);
  return {
    marks: on ? (read.data ?? {}) : null,
    pending: extras.isPending,
    outOfDate: on && outOfDate,
  };
}
