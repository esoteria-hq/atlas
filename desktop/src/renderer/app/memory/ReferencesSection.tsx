// User-managed references (links, uploaded files, pasted text) under What Atlas knows.
import { useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";
import {
  type AddReferenceInput,
  type ReferenceItem,
  type ReferenceKind,
  useReferenceActions,
} from "../../api/references";
import { Icon, type IconName } from "../../components/icon";
import { Modal } from "../../components/modal";
import { Skeleton } from "../../components/page";
import { Plate } from "../../components/plate";
import { Button } from "../../components/ui/button";
import { WalkGroup } from "../../components/walk";
import { attempt } from "../../lib/attempt";
import { useOffline } from "../../store/reach";
import { FIELD_LOOK } from "../../components/ui/field";
import { Segmented } from "../../components/ui/segmented";
import { Found } from "./MemoryLeaf";

const MAX_FILE_BYTES = 5 * 1024 * 1024;
const KINDS: readonly [ReferenceKind, string][] = [
  ["link", "Link"],
  ["file", "File"],
  ["text", "Text"],
];
const KIND_ICON: Record<ReferenceKind, IconName> = { link: "globe", file: "file", text: "quote" };

export function ReferencesSection({
  references,
  find,
  loading,
  disabled,
}: {
  references: readonly ReferenceItem[];
  find: string;
  loading: boolean;
  disabled: boolean;
}) {
  const offline = useOffline();
  const actions = useReferenceActions();
  /** Open with the file just dropped, or with nothing yet. */
  const [adding, setAdding] = useState<{ file: File | null } | null>(null);
  const [over, setOver] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [reading, setReading] = useState<ReferenceItem | null>(null);

  const terms = find.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const filtered = references.filter((item) => {
    const haystack = [
      item.title,
      item.note,
      ...item.topics,
      item.url ?? "",
      item.fileName ?? "",
      item.preview ?? "",
    ]
      .join(" ")
      .toLowerCase();
    return terms.every((term) => haystack.includes(term));
  });
  const off = disabled || offline;

  const remove = async (item: ReferenceItem) => {
    if (offline || busyId !== null) return;
    setBusyId(item.id);
    setError("");
    const result = await attempt(actions.remove(item.id));
    if (!result.ok) setError(messageOf(result.error, "Atlas couldn't remove that reference."));
    setBusyId(null);
  };
  const add = (file: File | null) => {
    setError("");
    setAdding({ file });
  };
  if (terms.length > 0 && filtered.length === 0) return null;
  return (
    <WalkGroup name="References" className="walk-rows memory-refs">
      {filtered.map((item) => (
        <ReferenceTile
          key={item.id}
          item={item}
          find={find}
          busy={busyId === item.id || off}
          onRead={() => setReading(item)}
          onRemove={() => void remove(item)}
        />
      ))}
      {!loading && terms.length === 0 && (
        <button
          type="button"
          data-raw="tile"
          data-walk-item=""
          data-over={over || undefined}
          aria-label="Add reference"
          disabled={off}
          onClick={() => add(null)}
          onDragOver={(event) => {
            event.preventDefault();
            setOver(true);
          }}
          onDragLeave={() => setOver(false)}
          onDrop={(event) => {
            event.preventDefault();
            setOver(false);
            const [file = null] = event.dataTransfer.files;
            if (file) add(file);
          }}
          className="memory-drop"
        >
          <Icon name="plus" size="m" />
          <span className="text-meta">
            {over ? "Let go to keep it" : "Drop a file, or add a link"}
          </span>
        </button>
      )}
      {error && (
        <p role="alert" className="m-0 w-[200px] text-meta text-ink-3">
          {error}
        </p>
      )}
      {adding && (
        <AddReference
          file={adding.file}
          disabled={off}
          onSave={async (input) => {
            const added = await actions.add(input);
            setAdding(null);
            return added;
          }}
          onClose={() => setAdding(null)}
        />
      )}
      {reading && <ReadReference item={reading} onClose={() => setReading(null)} />}
    </WalkGroup>
  );
}

/** One thing the user gave Atlas to go by: what kind it is, and a look at what it says. */
function ReferenceTile({
  item,
  find,
  busy,
  onRead,
  onRemove,
}: {
  item: ReferenceItem;
  find: string;
  busy: boolean;
  onRead: () => void;
  onRemove: () => void;
}) {
  return (
    <div data-walk-item="" data-walk-name={item.title} className="leaf memory-ref">
      <div className="flex items-start gap-2.5">
        <Plate icon={KIND_ICON[item.kind]} />
        <span className="line-clamp-2 min-w-0 flex-1 self-center text-body leading-[1.35] font-medium [overflow-wrap:anywhere] text-ink">
          <Found text={item.title} find={find} />
        </span>
      </div>
      {item.note && (
        <p className="m-0 line-clamp-2 text-meta leading-[1.45] text-ink-2">{item.note}</p>
      )}
      {item.kind === "link" && item.url ? (
        <a
          href={item.url}
          target="_blank"
          rel="noreferrer"
          className="truncate text-meta text-ink-3 underline decoration-hair underline-offset-[3px] hover:text-ink"
        >
          {item.url}
        </a>
      ) : (
        item.preview && (
          <p className="m-0 line-clamp-3 text-meta leading-[1.45] [overflow-wrap:anywhere] text-ink-3">
            {item.preview}
          </p>
        )
      )}
      <div className="mt-auto flex min-h-[30px] items-center gap-2 text-faint text-ink-3">
        <span className="flex min-w-0 flex-1 gap-1.5 truncate">
          {item.topics.map((topic) => (
            <span key={topic}>{topic}</span>
          ))}
          {item.kind === "file" && item.topics.length === 0 && formatBytes(item.bytes)}
        </span>
        <span className="memory-quiet flex gap-1">
          {item.kind !== "link" && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              aria-label={`Preview reference: ${item.title}`}
              disabled={busy}
              onClick={onRead}
            >
              Read
            </Button>
          )}
          <Button
            type="button"
            variant="decline"
            size="sm"
            aria-label={`Remove reference: ${item.title}`}
            disabled={busy}
            onClick={onRemove}
          >
            Remove
          </Button>
        </span>
      </div>
    </div>
  );
}

function ReadReference({ item, onClose }: { item: ReferenceItem; onClose: () => void }) {
  const actions = useReferenceActions();
  const read = useQuery({
    queryKey: ["references", "read", item.id],
    queryFn: () => actions.read(item.id),
  });
  return (
    <Modal title={item.title} size="lg" onClose={onClose}>
      {read.isPending ? (
        <Skeleton />
      ) : read.isError ? (
        <p role="alert" className="m-0 text-body text-ink-2">
          {messageOf(read.error, "Atlas couldn't open that reference.")}
        </p>
      ) : read.data.isBinary ? (
        <p className="m-0 text-body text-ink-2">
          {item.fileName} ({formatBytes(item.bytes)}). Atlas reads it when you ask.
        </p>
      ) : (
        <pre className="m-0 font-sans text-body leading-[1.55] whitespace-pre-wrap [overflow-wrap:anywhere] text-ink">
          {read.data.content ?? ""}
        </pre>
      )}
    </Modal>
  );
}

function AddReference({
  file: dropped,
  disabled,
  onSave,
  onClose,
}: {
  /** A file dropped on the page, already in the form. */
  file: File | null;
  disabled: boolean;
  onSave: (input: AddReferenceInput) => Promise<ReferenceItem>;
  onClose: () => void;
}) {
  const id = useId();
  const [kind, setKind] = useState<ReferenceKind>(dropped ? "file" : "link");
  const [title, setTitle] = useState(dropped?.name ?? "");
  const [url, setUrl] = useState("");
  const [text, setText] = useState("");
  const [note, setNote] = useState("");
  const [topicsText, setTopicsText] = useState("");
  const [file, setFile] = useState<File | null>(dropped);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState("");

  const pickFile = (picked: File | null) => {
    setFormError("");
    setFile(picked);
    if (picked && !title.trim()) setTitle(picked.name);
  };

  const submit = async () => {
    if (saving || disabled) return;
    setFormError("");
    const cleanTitle = title.trim();
    if (!cleanTitle) {
      setFormError("Title is required.");
      return;
    }
    const topics = topicsText
      .split(",")
      .map((entry) => entry.trim())
      .filter(Boolean);
    let payload: AddReferenceInput;
    if (kind === "link") {
      payload = { kind: "link", title: cleanTitle, url: url.trim(), note: note.trim(), topics };
    } else if (kind === "text") {
      payload = { kind: "text", title: cleanTitle, text, note: note.trim(), topics };
    } else {
      const wrong = !file
        ? "Choose a file to upload."
        : file.size === 0
          ? "That file is empty."
          : file.size > MAX_FILE_BYTES
            ? "File exceeds the 5 MB reference limit."
            : null;
      if (wrong || !file) {
        setFormError(wrong ?? "");
        return;
      }
      payload = {
        kind: "file",
        title: cleanTitle,
        fileName: file.name,
        fileBase64: bytesToBase64(new Uint8Array(await file.arrayBuffer())),
        note: note.trim(),
        topics,
      };
    }
    setSaving(true);
    const saved = await attempt(onSave(payload));
    setSaving(false);
    if (!saved.ok) setFormError(messageOf(saved.error, "Atlas couldn't save that reference."));
  };

  return (
    <Modal
      title="Add a reference"
      onClose={onClose}
      foot={
        <>
          <Button type="button" disabled={saving} onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" form={id} variant="primary" disabled={saving || disabled}>
            {saving ? "Saving…" : "Save reference"}
          </Button>
        </>
      }
    >
      <form
        id={id}
        aria-label="Add reference"
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
        className="flex flex-col gap-3"
      >
        <div>
          <Segmented
            label="Reference kind"
            size="sm"
            value={kind}
            disabled={saving || disabled}
            options={KINDS.map(([value, label]) => ({ value, label }))}
            onChange={(value) => {
              setKind(value);
              setFormError("");
            }}
          />
        </div>
        <input
          type="text"
          aria-label="Reference title"
          placeholder="Title"
          value={title}
          maxLength={200}
          disabled={saving || disabled}
          onChange={(event) => setTitle(event.target.value)}
          className={`${FIELD_LOOK} w-full px-3 py-2 text-row`}
        />
        {kind === "link" && (
          <input
            type="url"
            aria-label="Reference URL"
            placeholder="https://example.com/doc"
            value={url}
            disabled={saving || disabled}
            onChange={(event) => setUrl(event.target.value)}
            className={`${FIELD_LOOK} w-full px-3 py-2 text-row`}
          />
        )}
        {kind === "text" && (
          <textarea
            data-raw="field"
            aria-label="Reference text"
            placeholder="Paste text to keep verbatim"
            rows={4}
            value={text}
            disabled={saving || disabled}
            onChange={(event) => setText(event.target.value)}
            className={`${FIELD_LOOK} w-full px-3 py-2 text-row`}
          />
        )}
        {kind === "file" && (
          <div className="flex flex-col gap-1">
            <input
              type="file"
              aria-label="Reference file"
              disabled={saving || disabled}
              onChange={(event) => pickFile(event.target.files?.[0] ?? null)}
              className="text-faint text-ink-2"
            />
            {file && <span className="text-faint text-ink-3">Selected: {file.name}</span>}
          </div>
        )}
        <div className="grid grid-cols-2 gap-2 max-[650px]:grid-cols-1">
          <input
            type="text"
            aria-label="Reference note"
            placeholder="Short note (optional)"
            value={note}
            maxLength={1000}
            disabled={saving || disabled}
            onChange={(event) => setNote(event.target.value)}
            className={`${FIELD_LOOK} w-full px-3 py-2 text-faint`}
          />
          <input
            type="text"
            aria-label="Reference topics"
            placeholder="Topics, separated by commas (optional)"
            value={topicsText}
            disabled={saving || disabled}
            onChange={(event) => setTopicsText(event.target.value)}
            className={`${FIELD_LOOK} w-full px-3 py-2 text-faint`}
          />
        </div>
        {formError && (
          <p role="alert" className="m-0 text-faint text-ink-3">
            {formError}
          </p>
        )}
      </form>
    </Modal>
  );
}

function bytesToBase64(bytes: Uint8Array): string {
  let binary = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function messageOf(error: unknown, fallback: string): string {
  return error instanceof Error && error.message.trim() ? error.message : fallback;
}
