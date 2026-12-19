// Scoped in-pane file chooser modal and downloads strip for Atlas's Chrome.
import { useRef, useState } from "react";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { MAX_FILE_BYTES } from "./page-frames";
import type { DownloadItem, NavAction, ShownFileChooser } from "./screen-view";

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

export interface MenuPoint {
  x: number;
  y: number;
}

export function PageContextMenu({
  point,
  canGoBack,
  canGoForward,
  url,
  onNav,
  onClose,
}: {
  point: MenuPoint;
  canGoBack: boolean;
  canGoForward: boolean;
  url: string | null;
  onNav: (action: NavAction, url?: string) => void;
  onClose: () => void;
}) {
  const copy = () => {
    if (!url) return;
    const clip = window.atlas?.clipboard;
    if (clip) clip.writeText(url);
    else if (navigator.clipboard) void navigator.clipboard.writeText(url).catch(() => undefined);
    onClose();
  };
  return (
    <div
      className="absolute inset-0 z-10"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
      onContextMenu={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <div
        role="menu"
        aria-label="Page actions"
        style={{ left: point.x, top: point.y }}
        className="absolute min-w-36 rounded-[6px] border border-hair-2 bg-paper py-1 shadow-lg"
      >
        {(
          [
            ["Back", !canGoBack, () => onNav("back")],
            ["Forward", !canGoForward, () => onNav("forward")],
            ["Reload", false, () => onNav("reload")],
          ] as const
        ).map(([label, disabled, run]) => (
          <button
            key={label}
            type="button"
            role="menuitem"
            data-raw="row"
            disabled={disabled}
            onClick={() => {
              run();
              onClose();
            }}
            className="block w-full px-3 py-1.5 text-left text-meta text-ink hover:bg-paper-3 disabled:cursor-default disabled:text-ink-3"
          >
            {label}
          </button>
        ))}
        {url && (
          <button
            type="button"
            role="menuitem"
            data-raw="row"
            onClick={copy}
            className="block w-full border-t border-hair-2 px-3 py-1.5 text-left text-meta text-ink hover:bg-paper-3"
          >
            Copy address
          </button>
        )}
      </div>
    </div>
  );
}
