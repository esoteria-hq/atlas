// Import Memory drawer: copy an export prompt or upload JSON from ChatGPT, Claude, or Grok,
// review the scrubbed diff (with PCI and forgotten-topic protection), and save selected items.
import { useQueryClient } from "@tanstack/react-query";
import { type ChangeEvent, useRef, useState } from "react";
import type {
  MemoryImportItem,
  MemoryImportPreviewResult,
  MemoryImportSource,
  MemoryImportTarget,
} from "../../../contract/generated";
import { useMemoryApi } from "../../api/engine-memory";
import { MEMORY_KEY } from "../../api/memory";
import { Drawer } from "../../components/drawer";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { Textarea } from "../../components/ui/textarea";
import { attempt } from "../../lib/attempt";
import { useTimer } from "../../lib/timers";
import { cn } from "../../lib/utils";

const DEFAULT_SOURCE: { id: MemoryImportSource; label: string; prompt: string } = {
  id: "chatgpt",
  label: "ChatGPT",
  prompt:
    "List everything you remember about me from ChatGPT Memory: my role, writing preferences, recurring projects, timezone, tools I use, and key people. Omit passwords or payment cards. Format as concise bullet points.",
};

const SOURCES: readonly { id: MemoryImportSource; label: string; prompt: string }[] = [
  DEFAULT_SOURCE,
  {
    id: "claude",
    label: "Claude",
    prompt:
      "Summarize everything you know about me from our profile and past projects: my role, communication preferences, recurring workflows, timezone, and teammates. Omit secrets or payment cards. Format as concise bullet points.",
  },
  {
    id: "grok",
    label: "Grok",
    prompt:
      "Export all personal context, preferences, recurring projects, and contacts you remember about me as concise bullet points. Exclude passwords, API keys, and payment cards.",
  },
  {
    id: "paste",
    label: "Paste / JSON",
    prompt:
      "Paste any notes or upload an exported JSON/text file. Atlas parses each item, strips payment cards or secrets, and lets you review every line before saving.",
  },
];

const TARGET_LABEL: Record<MemoryImportTarget, string> = {
  about: "About you",
  context: "Context",
  preferences: "Preference",
  business: "Fact",
  rolodex: "Rolodex",
};

export function MemoryImportDrawer({ onClose }: { onClose: () => void }) {
  const api = useMemoryApi();
  const queryClient = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);
  const [source, setSource] = useState<MemoryImportSource>("chatgpt");
  const [rawText, setRawText] = useState("");
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const copiedTimer = useTimer();
  const [preview, setPreview] = useState<MemoryImportPreviewResult | null>(null);
  const [selectedIds, setSelectedIds] = useState<ReadonlySet<string>>(new Set());

  const activeSource = SOURCES.find((s) => s.id === source) ?? DEFAULT_SOURCE;

  const copyPrompt = () => {
    void navigator.clipboard?.writeText(activeSource.prompt).catch(() => {});
    setCopied(true);
    copiedTimer.start(1500, () => setCopied(false));
  };

  const handleFile = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;
    void file.text().then((text) => {
      setRawText(text);
      setPreview(null);
      setError(null);
    });
  };

  const runPreview = async () => {
    if (!api.importPreview) {
      setError("Memory import isn't available right now.");
      return;
    }
    if (!rawText.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const result = await api.importPreview(source, rawText);
      setPreview(result);
      setSelectedIds(
        new Set(result.items.filter((item) => item.status === "ready").map((item) => item.id)),
      );
    } catch {
      setError("Atlas couldn't parse that export. Try pasting plain bullet points.");
    }
    setBusy(false);
  };

  const toggleItem = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const commitImport = async () => {
    if (!api.importCommit || !preview) return;
    const chosen = preview.items.filter(
      (item) => item.status === "ready" && selectedIds.has(item.id),
    );
    if (chosen.length === 0) return;
    setBusy(true);
    setError(null);
    const done = await attempt(
      api.importCommit(
        source,
        chosen.map((item) => ({
          target: item.target,
          text: item.text,
          person_name: item.person_name ?? null,
        })),
      ),
    );
    if (!done.ok) {
      setError("Atlas couldn't save those imported memories. Try again.");
      setBusy(false);
      return;
    }
    await queryClient.invalidateQueries({ queryKey: [...MEMORY_KEY] });
    toast(
      done.value.imported === 1
        ? "Imported 1 memory into What Atlas knows."
        : `Imported ${done.value.imported} memories into What Atlas knows.`,
    );
    setBusy(false);
    onClose();
  };

  const selectedCount = preview
    ? preview.items.filter((item) => item.status === "ready" && selectedIds.has(item.id)).length
    : 0;

  return (
    <Drawer
      title="Import memory"
      sub={
        <p className="m-0 text-faint text-ink-3">
          Bring over context from ChatGPT, Claude, or Grok. Secrets and forgotten topics stay out.
        </p>
      }
      onClose={onClose}
      foot={
        preview ? (
          <>
            <Button variant="ghost" size="sm" onClick={() => setPreview(null)} disabled={busy}>
              Back
            </Button>
            <Button
              size="sm"
              disabled={busy || selectedCount === 0}
              onClick={() => void commitImport()}
            >
              {busy ? "Importing…" : `Import selected (${selectedCount})`}
            </Button>
          </>
        ) : (
          <>
            <Button variant="ghost" size="sm" onClick={onClose} disabled={busy}>
              Cancel
            </Button>
            <Button size="sm" disabled={busy || !rawText.trim()} onClick={() => void runPreview()}>
              {busy ? "Reviewing…" : "Review import"}
            </Button>
          </>
        )
      }
    >
      <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label="Import source">
        {SOURCES.map((entry) => (
          <Button
            key={entry.id}
            size="sm"
            variant={source === entry.id ? "primary" : "quiet"}
            aria-pressed={source === entry.id}
            onClick={() => {
              setSource(entry.id);
              setPreview(null);
            }}
          >
            {entry.label}
          </Button>
        ))}
      </div>

      {!preview ? (
        <div className="flex flex-col gap-3">
          <div className="flex flex-col gap-1.5 rounded-[10px] border border-hair bg-paper p-3">
            <div className="flex items-center justify-between gap-2">
              <span className="text-faint font-medium text-ink-2">
                1. Copy prompt for {activeSource.label}
              </span>
              <Button variant="quiet" size="sm" onClick={copyPrompt}>
                {copied ? "Copied" : "Copy prompt"}
              </Button>
            </div>
            <p className="m-0 text-faint text-ink-3">{activeSource.prompt}</p>
          </div>

          <div className="flex flex-col gap-1.5">
            <div className="flex items-center justify-between gap-2">
              <label htmlFor="memory-import-input" className="text-faint font-medium text-ink-2">
                2. Paste reply or upload JSON/text
              </label>
              <Button variant="ghost" size="sm" onClick={() => fileRef.current?.click()}>
                Choose file
              </Button>
              <input
                ref={fileRef}
                type="file"
                accept=".json,.txt,.md"
                aria-label="Import memory file"
                className="sr-only"
                onChange={handleFile}
              />
            </div>
            <Textarea
              id="memory-import-input"
              aria-label="Memory export text"
              placeholder="Paste bullet points or JSON export here…"
              rows={7}
              value={rawText}
              onChange={(event) => setRawText(event.target.value)}
            />
          </div>
        </div>
      ) : (
        <div className="flex flex-col gap-2.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-faint font-medium text-ink-2">Review what Atlas will learn</span>
            <span className="text-faint text-ink-3">
              {preview.ready_count} ready · {preview.protected_count} protected
            </span>
          </div>
          {preview.items.length === 0 ? (
            <p className="m-0 text-faint text-ink-3">
              No memory lines were found in that text. Try pasting bullet points.
            </p>
          ) : (
            <ul
              aria-label="Parsed import items"
              className="m-0 flex list-none flex-col divide-y divide-hair rounded-[10px] border border-hair bg-paper p-0"
            >
              {preview.items.map((item) => (
                <ImportRow
                  key={item.id}
                  item={item}
                  checked={selectedIds.has(item.id)}
                  onToggle={() => toggleItem(item.id)}
                />
              ))}
            </ul>
          )}
        </div>
      )}

      {error && (
        <p role="alert" className="m-0 text-faint text-bad">
          {error}
        </p>
      )}
    </Drawer>
  );
}

function ImportRow({
  item,
  checked,
  onToggle,
}: {
  item: MemoryImportItem;
  checked: boolean;
  onToggle: () => void;
}) {
  const ready = item.status === "ready";
  return (
    <li className={cn("flex items-start gap-2.5 px-3 py-2.5", !ready && "opacity-75")}>
      <input
        type="checkbox"
        checked={ready && checked}
        disabled={!ready}
        aria-label={`Import: ${item.text}`}
        className="mt-1 h-3.5 w-3.5 shrink-0"
        onChange={onToggle}
      />
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <Chip>{TARGET_LABEL[item.target]}</Chip>
          {item.status === "scrubbed" && (
            <Chip tone="ink">
              {item.obfuscated_secret ? "Obfuscated secret scrubbed" : "Secret scrubbed"}
            </Chip>
          )}
          {item.status === "forgotten" && <Chip tone="work">Previously forgotten</Chip>}
          {item.status === "duplicate" && <Chip>Already known</Chip>}
          {item.status === "threat" && <Chip tone="ink">Blocked</Chip>}
        </div>
        <p className="m-0 break-words text-row text-ink">{item.text}</p>
        {item.note && <p className="m-0 text-faint text-ink-3">{item.note}</p>}
      </div>
    </li>
  );
}
