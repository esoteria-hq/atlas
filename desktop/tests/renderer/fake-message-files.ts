// Files sent with a chat message, as the engine keeps them (`message_file.*`): what arrived of
// each, whether it was kept, the words, sheets and drawn picture the engine reads of one, and a
// refusal a test sets.
import type {
  FilePictureResult,
  MessageFileView,
  RpcMethods,
  SheetView,
} from "../../src/contract/generated";
import { RPC_ERROR_CODES } from "../../src/contract/generated";

type Method =
  | "message_file.start"
  | "message_file.write"
  | "message_file.received"
  | "message_file.finish"
  | "message_file.read"
  | "message_file.text"
  | "message_file.sheets"
  | "message_file.picture"
  | "message_file.remove";
type Handlers = {
  [M in Method]: (
    params: RpcMethods[M]["params"],
    exchange: {
      answer(result: RpcMethods[M]["result"]): void;
      refuse(error: { code: number; message: string }): void;
    },
  ) => void;
};

interface Sent {
  session_id: string;
  name: string;
  media_type: string;
  size: number;
  /** The chunks as they came, base64. */
  data: string[];
  kept: boolean;
}

const NOT_HERE = {
  code: RPC_ERROR_CODES.INVALID_PARAMS,
  message: "That file wasn't sent in this chat.",
};

export class FakeMessageFiles {
  /** By id, in the order they were started. */
  readonly sent = new Map<string, Sent>();
  /** Ids taken back from a card question before it was answered. */
  readonly removed = new Set<string>();
  /** A refusal every `message_file.start` gets, as when the engine refuses a file. */
  refusal: string | null = null;
  /** The write that arrives but whose answer is lost, counting from 1, and what the test does
   * then (drops the network). */
  losing: { write: number; then: () => void } | null = null;
  private writes = 0;
  /** `message_file.finish` answers kept back while a hold is on (`holdFinish`). */
  private finishing: (() => void)[] | null = null;
  /** The words the engine reads of a sent file (`message_file.text`), by its name. */
  readonly words = new Map<string, string>();
  /** A sent workbook's sheets as the engine reads them (`message_file.sheets`), by its name. */
  readonly sheets = new Map<string, SheetView[]>();
  /** A sent HEIC or TIFF as the engine draws it for the pane (`message_file.picture`), by its
   * name. */
  readonly pictures = new Map<string, FilePictureResult>();

  /** The kept file `file_id` names when it was sent in `session_id`, else undefined. */
  private keptIn(session_id: string, file_id: string): Sent | undefined {
    const file = this.sent.get(file_id);
    return file?.kept && file.session_id === session_id ? file : undefined;
  }

  /** How much of `file_id` has arrived. */
  private arrived(file_id: string): number {
    return this.sent.get(file_id)?.data.reduce((sum, chunk) => sum + atob(chunk).length, 0) ?? 0;
  }

  /** Keeps each file's last step (`message_file.finish`) unanswered, as a slow upload does,
   * until the returned function lets them all answer. */
  holdFinish(): () => void {
    this.finishing = [];
    return () => {
      const held = this.finishing ?? [];
      this.finishing = null;
      for (const answer of held) answer();
    };
  }

  /** The files a message names, as `session.history` lists them on it. */
  viewsOf(ids: readonly string[]): MessageFileView[] {
    return ids.map((id) => {
      const file = this.sent.get(id);
      return {
        id,
        name: file?.name ?? "",
        media_type: file?.media_type ?? "",
        size: file?.size ?? 0,
      };
    });
  }

  readonly handlers: Handlers = {
    "message_file.start": ({ session_id, name, media_type, size }, { answer, refuse }) => {
      if (this.refusal)
        return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: this.refusal });
      const file_id = `mf-${this.sent.size + 1}`;
      this.sent.set(file_id, { session_id, name, media_type, size, data: [], kept: false });
      answer({ file_id });
    },
    "message_file.write": ({ file_id, offset, data }, { answer, refuse }) => {
      const file = this.sent.get(file_id);
      if (offset !== this.arrived(file_id))
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: `Expected the chunk at offset ${this.arrived(file_id)}, not ${offset}.`,
        });
      file?.data.push(data);
      this.writes += 1;
      if (this.losing?.write === this.writes) return this.losing.then();
      answer({ received: this.arrived(file_id) });
    },
    "message_file.received": ({ file_id }, { answer }) => {
      answer({ received: this.arrived(file_id) });
    },
    "message_file.finish": ({ file_id }, { answer }) => {
      const finish = () => {
        const file = this.sent.get(file_id);
        if (file) file.kept = true;
        answer({ file: this.viewsOf([file_id])[0] as MessageFileView });
      };
      if (this.finishing) this.finishing.push(finish);
      else finish();
    },
    // As the engine: the whole file at once, only in the chat it was sent in.
    "message_file.read": ({ session_id, file_id }, { answer, refuse }) => {
      const file = this.keptIn(session_id, file_id);
      if (!file) return refuse(NOT_HERE);
      const whole = file.data.map((chunk) => atob(chunk)).join("");
      answer({ data: btoa(whole), next_offset: whole.length, eof: true, digest: "fake" });
    },
    "message_file.text": ({ session_id, file_id }, { answer, refuse }) => {
      const file = this.keptIn(session_id, file_id);
      if (!file) return refuse(NOT_HERE);
      const words = this.words.get(file.name);
      if (words === undefined)
        return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: "No words in this file." });
      answer({ content: words, truncated: false });
    },
    "message_file.sheets": ({ session_id, file_id }, { answer, refuse }) => {
      const file = this.keptIn(session_id, file_id);
      if (!file) return refuse(NOT_HERE);
      const sheets = this.sheets.get(file.name);
      if (!sheets)
        return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: "Not a spreadsheet." });
      answer({ sheets });
    },
    "message_file.picture": ({ session_id, file_id }, { answer, refuse }) => {
      const file = this.keptIn(session_id, file_id);
      if (!file) return refuse(NOT_HERE);
      const picture = this.pictures.get(file.name);
      if (!picture)
        return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: "Not a picture." });
      answer(picture);
    },
    "message_file.remove": ({ file_id }, { answer }) => {
      const removed = this.sent.has(file_id) && !this.removed.has(file_id);
      if (removed) this.removed.add(file_id);
      answer({ removed });
    },
  };
}
