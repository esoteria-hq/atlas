// User-managed references (links, uploaded files, pasted text) under What Atlas knows.
import { useState } from "react";
import {
  type AddReferenceInput,
  type ReferenceItem,
  type ReferenceKind,
  useReferenceActions,
} from "../../api/references";
import { SectionLabel, Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { useOffline } from "../../store/reach";

const MAX_FILE_BYTES = 5 * 1024 * 1024;
const KINDS: readonly [ReferenceKind, string][] = [
  ["link", "Link"],
  ["file", "File"],
  ["text", "Text"],
];
const KIND_LABEL: Record<ReferenceKind, string> = {
  link: "Link",
  file: "File",
  text: "Text",
};

interface LoadedPreview {
  content: string | null;
  isBinary: boolean;
}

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
  const [adding, setAdding] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [openId, setOpenId] = useState<string | null>(null);
  const [previews, setPreviews] = useState<Record<string, LoadedPreview>>({});

  const needle = find.trim().toLowerCase();
  const terms = needle ? needle.split(/\s+/) : [];
  const filtered = terms.length
    ? references.filter((item) => {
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
      })
    : references;

  const togglePreview = async (item: ReferenceItem) => {
    if (openId === item.id) {
      setOpenId(null);
      return;
    }
    setOpenId(item.id);
    if (previews[item.id] !== undefined) return;
    setError("");
    const result = await attempt(actions.read(item.id));
    if (!result.ok) {
      setError(messageOf(result.error, "Atlas couldn't open that reference."));
      return;
    }
    setPreviews((prev) => ({
      ...prev,
      [item.id]: { content: result.value.content, isBinary: result.value.isBinary },
    }));
  };

  const remove = async (item: ReferenceItem) => {
    if (offline || busyId !== null) return;
    setBusyId(item.id);
    setError("");
    const result = await attempt(actions.remove(item.id));
    if (!result.ok) setError(messageOf(result.error, "Atlas couldn't remove that reference."));
    else if (openId === item.id) setOpenId(null);
    setBusyId(null);
  };

  return (
    <section aria-label="References" className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <SectionLabel>References</SectionLabel>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          disabled={disabled || offline}
          onClick={() => {
            setError("");
            setAdding((was) => !was);
          }}
        >
          {adding ? "Close" : "+ Add reference"}
        </Button>
      </div>
      {error && (
        <p role="alert" className="m-0 text-ink-3">
          {error}
        </p>
      )}
      {adding && (
        <AddReferenceForm
          disabled={disabled || offline}
          onSave={async (input) => {
            const added = await actions.add(input);
            setAdding(false);
            return added;
          }}
          onCancel={() => setAdding(false)}
        />
      )}
      {loading ? (
        <Skeleton />
      ) : filtered.length > 0 ? (
        <ul className="m-0 flex list-none flex-col overflow-hidden rounded-[14px] bg-paper-2 p-0 shadow-(--shadow-card)">
          {filtered.map((item) => (
            <ReferenceRow
              key={item.id}
              item={item}
              open={openId === item.id}
              loaded={previews[item.id] ?? null}
              busy={busyId === item.id || disabled || offline}
              onTogglePreview={() => void togglePreview(item)}
              onRemove={() => void remove(item)}
            />
          ))}
        </ul>
      ) : needle && references.length > 0 ? (
        <p className="m-0 text-ink-3">No matching references.</p>
      ) : null}
    </section>
  );
}

function ReferenceRow({
  item,
  open,
  loaded,
  busy,
  onTogglePreview,
  onRemove,
}: {
  item: ReferenceItem;
  open: boolean;
  loaded: LoadedPreview | null;
  busy: boolean;
  onTogglePreview: () => void;
  onRemove: () => void;
}) {
  return (
    <li className="group/ref relative [&+li>div]:border-t">
      <div className="grid grid-cols-[minmax(0,1fr)_auto] items-start gap-3 border-hair-2 px-4 py-3 max-[650px]:grid-cols-[minmax(0,1fr)]">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-paper px-2 py-0.5 text-[11px] font-medium text-ink-2">
              {KIND_LABEL[item.kind]}
            </span>
            <span className="font-medium leading-[1.55] text-ink [overflow-wrap:anywhere]">
              {item.title}
            </span>
            {item.kind === "file" && item.fileName && (
              <span className="text-faint text-ink-3">
                {item.fileName} ({formatBytes(item.bytes)})
              </span>
            )}
          </div>
          {item.note && (
            <p className="mt-1 mb-0 truncate text-faint text-ink-2" title={item.note}>
              {item.note}
            </p>
          )}
          {item.kind === "link" && item.url && (
            <p className="mt-1 mb-0 truncate text-faint text-ink-3">
              <a
                href={item.url}
                target="_blank"
                rel="noreferrer"
                className="text-ink-2 underline-offset-2 hover:underline"
              >
                {item.url}
              </a>
            </p>
          )}
          {item.topics.length > 0 && (
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {item.topics.map((topic) => (
                <span
                  key={topic}
                  className="rounded-full bg-paper px-2 py-0.5 text-[11px] text-ink-3"
                >
                  {topic}
                </span>
              ))}
            </div>
          )}
          {open && item.kind !== "link" && (
            <div className="mt-2 rounded-[10px] bg-paper px-3 py-2 text-faint text-ink-2">
              {loaded === null ? (
                <span>Loading…</span>
              ) : loaded.isBinary ? (
                <span>Binary file ({formatBytes(item.bytes)}). Atlas reads it when you ask.</span>
              ) : (
                <pre className="m-0 max-h-[240px] overflow-auto whitespace-pre-wrap font-sans text-faint text-ink">
                  {loaded.content ?? ""}
                </pre>
              )}
            </div>
          )}
        </div>
        <div className="flex gap-1">
          {item.kind !== "link" && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              aria-expanded={open}
              aria-label={`${open ? "Hide" : "Preview"} reference: ${item.title}`}
              disabled={busy}
              onClick={onTogglePreview}
            >
              {open ? "Hide" : "Preview"}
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
        </div>
      </div>
    </li>
  );
}

function AddReferenceForm({
  disabled,
  onSave,
  onCancel,
}: {
  disabled: boolean;
  onSave: (input: AddReferenceInput) => Promise<ReferenceItem>;
  onCancel: () => void;
}) {
  const [kind, setKind] = useState<ReferenceKind>("link");
  const [title, setTitle] = useState("");
  const [url, setUrl] = useState("");
  const [text, setText] = useState("");
  const [note, setNote] = useState("");
  const [topicsText, setTopicsText] = useState("");
  const [fileName, setFileName] = useState<string | null>(null);
  const [fileBase64, setFileBase64] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState("");

  const handleFile = async (file: File | null) => {
    setFormError("");
    if (!file) {
      setFileName(null);
      setFileBase64(null);
      return;
    }
    if (file.size === 0) {
      setFormError("That file is empty.");
      return;
    }
    if (file.size > MAX_FILE_BYTES) {
      setFormError("File exceeds the 5 MB reference limit.");
      return;
    }
    const bytes = new Uint8Array(await file.arrayBuffer());
    setFileName(file.name);
    setFileBase64(bytesToBase64(bytes));
    if (!title.trim()) setTitle(file.name);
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
      if (!fileName || !fileBase64) {
        setFormError("Choose a file to upload.");
        return;
      }
      payload = {
        kind: "file",
        title: cleanTitle,
        fileName,
        fileBase64,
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
    <form
      aria-label="Add reference"
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
      className="flex flex-col gap-3 rounded-[14px] bg-paper-2 p-4 shadow-(--shadow-card)"
    >
      <div role="group" aria-label="Reference kind" className="flex flex-wrap gap-1.5">
        {KINDS.map(([value, label]) => (
          <button
            key={value}
            data-raw="chip"
            type="button"
            aria-pressed={kind === value}
            disabled={saving || disabled}
            onClick={() => {
              setKind(value);
              setFormError("");
            }}
            className={cn(
              "inline-flex items-center rounded-full px-3 py-1 text-faint font-medium transition-colors",
              kind === value
                ? "bg-ink text-paper-2"
                : "bg-paper text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)] hover:text-ink",
            )}
          >
            {label}
          </button>
        ))}
      </div>
      <input
        type="text"
        aria-label="Reference title"
        placeholder="Title"
        value={title}
        maxLength={200}
        disabled={saving || disabled}
        onChange={(event) => setTitle(event.target.value)}
        className="w-full rounded-[10px] bg-paper px-3 py-2 text-row text-ink outline-none shadow-[inset_0_0_0_1px_var(--color-hair-2)] placeholder:text-ink-3"
      />
      {kind === "link" && (
        <input
          type="url"
          aria-label="Reference URL"
          placeholder="https://example.com/doc"
          value={url}
          disabled={saving || disabled}
          onChange={(event) => setUrl(event.target.value)}
          className="w-full rounded-[10px] bg-paper px-3 py-2 text-row text-ink outline-none shadow-[inset_0_0_0_1px_var(--color-hair-2)] placeholder:text-ink-3"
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
          className="w-full rounded-[10px] bg-paper px-3 py-2 text-row text-ink outline-none shadow-[inset_0_0_0_1px_var(--color-hair-2)] placeholder:text-ink-3"
        />
      )}
      {kind === "file" && (
        <div className="flex flex-col gap-1">
          <input
            type="file"
            aria-label="Reference file"
            disabled={saving || disabled}
            onChange={(event) => void handleFile(event.target.files?.[0] ?? null)}
            className="text-faint text-ink-2"
          />
          {fileName && <span className="text-faint text-ink-3">Selected: {fileName}</span>}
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
          className="w-full rounded-[10px] bg-paper px-3 py-2 text-faint text-ink outline-none shadow-[inset_0_0_0_1px_var(--color-hair-2)] placeholder:text-ink-3"
        />
        <input
          type="text"
          aria-label="Reference topics"
          placeholder="Topics, separated by commas (optional)"
          value={topicsText}
          disabled={saving || disabled}
          onChange={(event) => setTopicsText(event.target.value)}
          className="w-full rounded-[10px] bg-paper px-3 py-2 text-faint text-ink outline-none shadow-[inset_0_0_0_1px_var(--color-hair-2)] placeholder:text-ink-3"
        />
      </div>
      {formError && (
        <p role="alert" className="m-0 text-faint text-ink-3">
          {formError}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <Button type="button" variant="ghost" size="sm" disabled={saving} onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" variant="quiet" size="sm" disabled={saving || disabled}>
          {saving ? "Saving…" : "Save reference"}
        </Button>
      </div>
    </form>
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
