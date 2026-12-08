// Scoped in-pane file chooser modal and downloads strip for Atlas's Chrome.
import { useRef, useState } from "react";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { MAX_FILE_BYTES } from "./page-frames";
import type { DownloadItem, ShownFileChooser } from "./screen-view";

export function FileChooserModal({
  chooser,
  onUpload,
  onCancel,
}: {
  chooser: ShownFileChooser;
  onUpload: (name: string, data: Uint8Array) => void;
  onCancel: () => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const pick = async (files: FileList | null) => {
    const first = files?.[0];
    if (!first) return;
    if (first.size > MAX_FILE_BYTES) {
      setProblem("Files must be 16 MB or smaller.");
      return;
    }
    const bytes = new Uint8Array(await first.arrayBuffer());
    onUpload(first.name, bytes);
    onCancel();
  };
  return (
    <div className="absolute inset-0 z-20 grid place-items-center bg-black/35 p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Choose a file to upload"
        className="w-full max-w-xs rounded-lg border border-hair-2 bg-paper p-4 shadow-lg"
      >
        <p className="m-0 text-meta font-medium text-ink">Choose a file to upload</p>
        <p className="mt-1.5 mb-0 text-faint text-ink-3">
          This site asked for a file. Pick one from your computer (up to 16 MB).
        </p>
        <input
          ref={input}
          type="file"
          multiple={chooser.multiple}
          aria-label="Select file"
          className="sr-only"
          onChange={(event) => void pick(event.target.files)}
        />
        {problem && (
          <p role="alert" className="mt-2 mb-0 text-faint text-ink-2">
            {problem}
          </p>
        )}
        <div className="mt-4 flex justify-end gap-2">
          <Button type="button" variant="ghost" size="sm" onClick={onCancel}>
            Cancel
          </Button>
          <Button type="button" size="sm" onClick={() => input.current?.click()}>
            Choose file
          </Button>
        </div>
      </div>
    </div>
  );
}

export function DownloadsStrip({
  downloads,
  onSave,
}: {
  downloads: DownloadItem[];
  onSave: (id: string) => void;
}) {
  if (downloads.length === 0) return null;
  return (
    <div
      role="region"
      aria-label="Downloads"
      className="flex flex-none items-center gap-2 overflow-x-auto border-t border-hair-2 bg-paper-2 px-3 py-1.5"
    >
      {downloads.map((item) => (
        <div
          key={item.id}
          className="flex max-w-60 flex-none items-center gap-1.5 rounded-md border border-hair-2 bg-paper px-2 py-1 text-faint"
        >
          <Icon name="download" size="xs" className="flex-none text-ink-3" />
          <span className="min-w-0 truncate text-ink" title={item.name}>
            {item.name}
          </span>
          {item.state === "completed" ? (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              aria-label={`Save ${item.name}`}
              onClick={() => onSave(item.id)}
            >
              Save
            </Button>
          ) : (
            <span className="flex-none text-ink-3">
              {item.state === "progressing" ? "Downloading…" : "Failed"}
            </span>
          )}
        </div>
      ))}
    </div>
  );
}
