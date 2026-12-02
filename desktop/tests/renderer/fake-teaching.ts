// Teach a task behind the renderer's typed engine boundary: Stop recording sends the user's
// message in the chat and starts a run there, as the engine does.
import type { RpcMethods, TeachingView } from "../../src/contract/generated";

type Method =
  "teaching.start" | "teaching.get" | "teaching.list" | "teaching.finish" | "teaching.cancel";
type Handlers = {
  [M in Method]: (
    params: RpcMethods[M]["params"],
    exchange: {
      answer(result: RpcMethods[M]["result"]): void;
      refuse(error: { code: number; message: string }): void;
    },
  ) => void;
};

/** The words a finished recording puts in the chat (`atlas/api/teaching_processor.py`'s LEARN). */
export const LEARN = "The recording is finished. Learn the task from it.";

export function demonstration(overrides: Partial<TeachingView> = {}): TeachingView {
  return {
    id: "report-demo",
    session_id: "s1",
    goal: "",
    state: "recording",
    started_at: Date.now() / 1000,
    deadline: Date.now() / 1000 + 600,
    detail: null,
    partial: false,
    ...overrides,
  };
}

export class FakeTeaching {
  entries: TeachingView[] = [];
  readProblem: string | null = null;
  /** What Stop answers instead of learning: an empty recording fails. */
  empty = false;
  /** `learn` sends the user's words in a chat and starts its run, as the engine does. */
  constructor(private learn: (sessionId: string, words: string) => void) {}
  private find(id: string) {
    const entry = this.entries.find((d) => d.id === id);
    if (!entry) throw new Error("No such demonstration.");
    return entry;
  }
  readonly handlers: Handlers = {
    "teaching.list": ({ session_id }, { answer, refuse }) => {
      if (this.readProblem) return refuse({ code: 5003, message: this.readProblem });
      answer({
        demonstrations: this.entries.filter((d) => !session_id || d.session_id === session_id),
      });
    },
    "teaching.get": ({ id }, { answer, refuse }) => {
      if (this.readProblem) return refuse({ code: 5003, message: this.readProblem });
      answer(this.find(id));
    },
    "teaching.start": ({ id, session_id, goal = "" }, { answer }) => {
      const entry = demonstration({ id, session_id, goal });
      this.entries.unshift(entry);
      answer(entry);
    },
    "teaching.finish": ({ id }, { answer }) => {
      const entry = this.find(id);
      if (entry.state !== "recording" && entry.state !== "captured") return answer(entry);
      if (this.empty) {
        Object.assign(entry, {
          state: "failed",
          detail: "The recording came out empty. Try again.",
        });
        return answer(entry);
      }
      entry.state = "learning";
      answer(entry);
      this.learn(entry.session_id, LEARN);
    },
    "teaching.cancel": ({ id }, { answer }) => {
      const entry = this.find(id);
      entry.state = "cancelled";
      answer(entry);
    },
  };
}
