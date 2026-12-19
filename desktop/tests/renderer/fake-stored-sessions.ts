// The fake engine's stored sessions, by id: their messages and titles, session.list and
// session.search.
import {
  type AttachedCard,
  type ChatMode,
  type Effort,
  type HistoryMessage,
  type HistoryPart,
  type MessageFileView,
  type MessageRole,
  type NextLook,
  RPC_ERROR_CODES,
  type RpcFailure,
  type RpcMethods,
} from "../../src/contract/generated";

import type { Handler } from "./fake-approval-cards-engine";

type WorkArea = NonNullable<RpcMethods["session.create"]["params"]["area"]>;
type CreateOptions = Pick<
  RpcMethods["session.create"]["params"],
  "area" | "chat_mode" | "model_override" | "effort_override"
>;
type ModelOptions = { model_override: string | null; effort_override: Effort | null };

/** A session the engine has stored: it is listed once its first message is. */
export interface StoredSession {
  title: string;
  messages: HistoryMessage[];
  lastActivityAt: number;
  /** When Atlas last sent the user a message there mid-run (SendToUser), which the engine stores
   * as it goes; the reply's own record comes only when the run ends. */
  lastSentAt?: number;
  teammateId?: string | null;
}

/** Each Comeback's Next look the chat shows, on any page, as `session.history` names them. */
export const nextLooks = ({ messages }: StoredSession): NextLook[] =>
  messages.flatMap(({ id, comeback }) =>
    comeback?.next_check_at != null ? [{ reply_id: id, at: comeback.next_check_at }] : [],
  );

export class FakeStoredSessions extends Map<string, StoredSession> {
  private now = Date.UTC(2026, 9, 9, 15, 0) / 1000;
  private ids = 0;
  /** The area page each chat was started from, kept the first time `session.create` says it. */
  private readonly areas = new Map<string, WorkArea>();
  private readonly modes = new Map<string, ChatMode>();
  private readonly modelOptions = new Map<string, ModelOptions>();

  /** The new chat `sessionId` was started from `area`'s page, kept for good; returns its id. */
  startedFrom(sessionId: string, area: WorkArea | null | undefined): string {
    if (area) this.areas.set(sessionId, area);
    return sessionId;
  }

  /** The new chat `sessionId` was started via `session.create`; returns its id. */
  createdWith(sessionId: string, options: CreateOptions = {}): string {
    this.startedFrom(sessionId, options.area);
    if (options.chat_mode) this.modes.set(sessionId, options.chat_mode);
    if (options.model_override !== undefined || options.effort_override !== undefined)
      this.modelOptions.set(sessionId, {
        model_override: options.model_override ?? null,
        effort_override: options.effort_override ?? null,
      });
    return sessionId;
  }

  /** Handlers for session list and metadata updates. */
  metadataHandlers(
    knows: (sessionId: string) => boolean,
  ): Pick<
    { [M in keyof RpcMethods]: Handler<M> },
    "session.list" | "session.set_area" | "session.set_model"
  > {
    return {
      "session.list": (_params, { answer }) => answer({ sessions: this.listed() }),
      "session.set_area": ({ session_id, area }, { answer, refuse }) =>
        this.has(session_id)
          ? (this.setArea(session_id, area), answer({ area }))
          : refuse(notFound(session_id)),
      "session.set_model": ({ session_id, model_override, effort_override }, { answer, refuse }) =>
        knows(session_id)
          ? answer(this.setModel(session_id, model_override, effort_override))
          : refuse(notFound(session_id)),
    };
  }

  setArea(sessionId: string, area: WorkArea | null): void {
    if (area) this.areas.set(sessionId, area);
    else this.areas.delete(sessionId);
  }

  setModel(
    sessionId: string,
    modelOverride: string | null | undefined,
    effortOverride: Effort | null | undefined,
  ): ModelOptions {
    const current = this.modelOptions.get(sessionId) ?? {
      model_override: null,
      effort_override: null,
    };
    const next: ModelOptions = {
      model_override: modelOverride === undefined ? current.model_override : modelOverride,
      effort_override: effortOverride === undefined ? current.effort_override : effortOverride,
    };
    this.modelOptions.set(sessionId, next);
    return next;
  }

  /**
   * Stores a message and returns its id. A reply's parts default to its text alone, as the engine
   * stores a reply that called no tools.
   */
  store(
    sessionId: string,
    role: MessageRole,
    text: string,
    parts: HistoryPart[] = role === "atlas" && text ? [{ kind: "text", text }] : [],
    {
      interrupted = false,
      files = [] as MessageFileView[],
      card = null as AttachedCard | null,
      thoughts = [] as string[],
      thoughtSeconds = null as number | null,
    } = {},
  ): number {
    this.touch(sessionId);
    const id = this.newId();
    this.session(sessionId).messages.push({
      id,
      role,
      text,
      created_at: this.now,
      parts,
      interrupted,
      compacted: false,
      files,
      ...(card && { card }),
      ...(thoughts.length > 0 ? { thoughts } : {}),
      ...(thoughtSeconds !== null ? { thought_seconds: thoughtSeconds } : {}),
    });
    return id;
  }

  /** The session moves on a minute, as when the engine stores something of it. */
  touch(sessionId: string): void {
    this.now += 60;
    this.session(sessionId).lastActivityAt = this.now;
  }

  /** Atlas sent the user a message mid-run: the session moves on, and it counts as a reply. */
  sent(sessionId: string): void {
    this.touch(sessionId);
    this.session(sessionId).lastSentAt = this.now;
  }

  /** The next message id, for a message the fake keeps only as a part of a reply. */
  newId(): number {
    return ++this.ids;
  }

  session(sessionId: string): StoredSession {
    let session = this.get(sessionId);
    if (!session) {
      session = { title: "", messages: [], lastActivityAt: this.now };
      this.set(sessionId, session);
    }
    return session;
  }

  /** The user's sessions as `session.list` answers them, most recently active first. */
  listed(): RpcMethods["session.list"]["result"]["sessions"] {
    return [...this]
      .sort(([, a], [, b]) => b.lastActivityAt - a.lastActivityAt)
      .map(([id, session]) => ({
        id,
        title: session.title,
        preview: session.messages.find((message) => message.role === "rep")?.text ?? "",
        last_activity_at: session.lastActivityAt,
        last_reply_at: lastReply(session),
        area: this.areas.get(id) ?? null,
        chat_mode: this.modes.get(id) ?? "teammate",
        teammate_id: session.teammateId ?? null,
        model_override: this.modelOptions.get(id)?.model_override ?? null,
        effort_override: this.modelOptions.get(id)?.effort_override ?? null,
      }));
  }

  /** The sessions `session.search` finds, each with its first matching message's snippet. */
  found(query: string): RpcMethods["session.search"]["result"]["sessions"] {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    return this.listed().flatMap((entry) => {
      const stored = this.get(entry.id);
      const hit = stored?.messages.find(({ text }) =>
        words.every((word) => text.toLowerCase().includes(word)),
      );
      if (!hit || words.length === 0) return [];
      const at = hit.text.toLowerCase().indexOf(words[0] ?? "");
      const end = at + (words[0]?.length ?? 0);
      const snippet = [
        { text: hit.text.slice(0, at), match: false },
        { text: hit.text.slice(at, end), match: true },
        { text: hit.text.slice(end), match: false },
      ].filter((part) => part.text);
      return [{ ...entry, snippet }];
    });
  }

  /** Edit and regenerate: the user's message `messageId` and everything after it leave the
   * stored conversation. Returns the engine's refusal, having changed nothing, when it has one. */
  truncate(sessionId: string, messageId: number, confirmed: boolean): RpcFailure["error"] | null {
    if (!confirmed)
      return {
        code: RPC_ERROR_CODES.INVALID_PARAMS,
        message: "truncate_before_message_id needs confirm_truncate: true",
      };
    const messages = this.get(sessionId)?.messages ?? [];
    const at = messages.findIndex(({ id, role }) => id === messageId && role === "rep");
    if (messages[at]?.compacted)
      return {
        code: RPC_ERROR_CODES.INVALID_PARAMS,
        message: `Message ${messageId} was compacted: Atlas summarized it to keep this long session going, so it can no longer be edited.`,
      };
    if (at === -1)
      return {
        code: RPC_ERROR_CODES.INVALID_PARAMS,
        message: `Message ${messageId} is not one of the rep's in this session.`, // allow-word: rep (the engine's own refusal, atlas/store/sessions.py)
      };
    messages.splice(at);
    return null;
  }
}

function lastReply(session: StoredSession): number | null {
  const finished = session.messages.filter((message) => message.role === "atlas").at(-1);
  const times = [session.lastSentAt, finished?.created_at].filter((at) => at !== undefined);
  return times.length > 0 ? Math.max(...times) : null;
}

/** What the engine refuses a request about a session it doesn't have with. */
export function notFound(sessionId: string): RpcFailure["error"] {
  return { code: RPC_ERROR_CODES.SESSION_NOT_FOUND, message: `No session '${sessionId}'.` };
}
