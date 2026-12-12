// Fake engine handler for durable user-managed references (`references.*`).
import { RPC_ERROR_CODES, type ReferenceView, type RpcMethods } from "../../src/contract/generated";

type Method = "references.list" | "references.add" | "references.remove" | "references.read";
type Handlers = {
  [M in Method]: (
    params: RpcMethods[M]["params"],
    exchange: {
      answer(result: RpcMethods[M]["result"]): void;
      refuse(error: { code: number; message: string }): void;
    },
  ) => void;
};

export class FakeReferences {
  items: ReferenceView[] = [];
  readonly contents = new Map<string, { content: string | null; isBinary: boolean }>();
  private nextId = 1;

  seed(item: ReferenceView, content?: string | null, isBinary = false): void {
    this.items = [item, ...this.items.filter((each) => each.id !== item.id)];
    this.contents.set(item.id, { content: content ?? item.url ?? null, isBinary });
  }

  readonly handlers: Handlers = {
    "references.list": (_params, { answer }) => answer({ references: structuredClone(this.items) }),
    "references.add": (params, { answer, refuse }) => {
      const title = params.title.trim();
      if (!title) {
        return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: "Title is required." });
      }
      if (params.kind === "link" && !/^https?:\/\/\S+/.test((params.url ?? "").trim())) {
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "URL must start with http:// or https:// and include a host.",
        });
      }
      if (params.kind === "text" && !(params.text ?? "").trim()) {
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "Text content is required for a text reference.",
        });
      }
      if (params.kind === "file" && !(params.file_base64 ?? "").trim()) {
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "File data is required for an uploaded file.",
        });
      }
      const id = `ref_${this.nextId++}`;
      const now = 1_791_000_000 + this.nextId;
      let bytes = 0;
      let storedContent: string | null = null;
      if (params.kind === "text" && params.text) {
        bytes = new TextEncoder().encode(params.text).length;
        storedContent = params.text;
      } else if (params.kind === "link") {
        storedContent = (params.url ?? "").trim();
      } else if (params.kind === "file" && params.file_base64) {
        const decoded = atob(params.file_base64);
        bytes = decoded.length;
        storedContent = decoded;
      }
      const view: ReferenceView = {
        id,
        kind: params.kind,
        title,
        url: params.kind === "link" ? (params.url ?? "").trim() : null,
        note: (params.note ?? "").trim(),
        topics: params.topics ?? [],
        file_name: params.kind === "file" ? (params.file_name ?? "file") : null,
        bytes,
        created_at: now,
        updated_at: now,
        preview:
          params.kind === "link"
            ? (params.url ?? "").trim()
            : params.kind === "text"
              ? (params.text ?? "").slice(0, 240)
              : (params.file_name ?? "file"),
      };
      this.items = [view, ...this.items];
      this.contents.set(id, { content: storedContent, isBinary: false });
      answer({ reference: structuredClone(view) });
    },
    "references.remove": ({ id }, { answer }) => {
      const before = this.items.length;
      this.items = this.items.filter((item) => item.id !== id);
      this.contents.delete(id);
      answer({ removed: this.items.length < before });
    },
    "references.read": ({ id }, { answer, refuse }) => {
      const found = this.items.find((item) => item.id === id);
      if (!found) {
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "That reference is no longer saved.",
        });
      }
      const stored = this.contents.get(id);
      answer({
        reference: structuredClone(found),
        content: stored?.content ?? null,
        is_binary: stored?.isBinary ?? false,
      });
    },
  };
}
