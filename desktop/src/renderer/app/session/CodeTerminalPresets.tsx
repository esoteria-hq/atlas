// Compact terminal preset launcher and inline creator for Atlas Code's interactive PTY pane.
import { type FormEvent, type ReactNode, useState } from "react";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { FIELD_GROUP, FIELD_LOOK } from "../../components/ui/field";
import { Popover, PopoverContent, PopoverTrigger } from "../../components/ui/popover";
import { Segmented } from "../../components/ui/segmented";
import {
  type CodeTerminalPreset,
  deleteCodePreset,
  saveCodePreset,
  useCodePresets,
} from "../../store/code-presets";

type PresetScope = "repo" | "global";

const SCOPE_OPTIONS = [
  { value: "repo", label: "This repo" },
  { value: "global", label: "All repos" },
] as const;

function isValidOptionalPreviewUrl(raw: string): boolean {
  const trimmed = raw.trim();
  if (!trimmed) return true;
  if (/^https?:\/\//i.test(trimmed)) return true;
  return /^(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?(?:\/|$)/i.test(trimmed);
}

function PresetRow({
  preset,
  onLaunch,
  onDelete,
}: {
  preset: CodeTerminalPreset;
  onLaunch: (preset: CodeTerminalPreset) => void;
  onDelete?: (id: string) => void;
}): ReactNode {
  return (
    <div className="flex min-w-0 items-center gap-1 rounded-[6px] pr-1 hover:bg-paper-3">
      <button
        type="button"
        data-raw="row"
        onClick={() => onLaunch(preset)}
        className="flex min-w-0 flex-1 flex-col gap-0.5 rounded-[6px] px-2 py-1.5 text-left outline-none focus-visible:ring-2 focus-visible:ring-ink"
      >
        <span className="flex min-w-0 items-center gap-1.5">
          <span className="min-w-0 truncate text-meta font-medium text-ink">{preset.name}</span>
          {!preset.builtIn && (
            <span className="flex-none text-faint text-ink-3">
              {preset.workspaceRoot === null ? "All repos" : "This repo"}
            </span>
          )}
        </span>
        <span className="flex min-w-0 items-center gap-1.5 font-mono text-faint text-ink-3">
          <span className="min-w-0 truncate">{preset.command}</span>
          {preset.previewUrl && <span className="flex-none truncate">· {preset.previewUrl}</span>}
        </span>
      </button>
      {!preset.builtIn && onDelete && (
        <Button
          type="button"
          variant="faint"
          size="icon-xs"
          aria-label={`Delete ${preset.name}`}
          title={`Delete ${preset.name}`}
          onClick={() => onDelete(preset.id)}
        >
          <Icon name="trash" size="xs" />
        </Button>
      )}
    </div>
  );
}

function NewPresetForm({
  workspaceRoot,
  onCancel,
  onSaved,
}: {
  workspaceRoot: string | null;
  onCancel: () => void;
  onSaved: () => void;
}): ReactNode {
  const canScopeToRepo = Boolean(workspaceRoot?.trim());
  const [name, setName] = useState("");
  const [command, setCommand] = useState("");
  const [previewUrl, setPreviewUrl] = useState("");
  const [scope, setScope] = useState<PresetScope>(canScopeToRepo ? "repo" : "global");
  const [error, setError] = useState<string | null>(null);
  const effectiveScope: PresetScope = canScopeToRepo ? scope : "global";

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!name.trim() || !command.trim()) {
      setError("Enter a name and a command.");
      return;
    }
    if (!isValidOptionalPreviewUrl(previewUrl)) {
      setError("Preview URL must start with http://, https://, or localhost.");
      return;
    }
    const saved = saveCodePreset({
      name,
      command,
      workspaceRoot: effectiveScope === "repo" ? workspaceRoot : null,
      ...(previewUrl.trim() ? { previewUrl } : {}),
    });
    if (!saved) {
      setError("Enter a name and a command.");
      return;
    }
    onSaved();
  };

  return (
    <form
      aria-label="New terminal preset"
      onSubmit={submit}
      className="flex flex-col gap-2.5 border-t border-hair-2 bg-paper p-2.5"
    >
      <label className={FIELD_GROUP}>
        <span>Name</span>
        <input
          type="text"
          placeholder="Dev server"
          value={name}
          onChange={(event) => {
            setName(event.target.value);
            if (error) setError(null);
          }}
          className={`${FIELD_LOOK} h-[30px] w-full px-2.5 text-meta`}
        />
      </label>
      <label className={FIELD_GROUP}>
        <span>Command</span>
        <input
          type="text"
          placeholder="bun run dev"
          value={command}
          autoComplete="off"
          spellCheck={false}
          onChange={(event) => {
            setCommand(event.target.value);
            if (error) setError(null);
          }}
          className={`${FIELD_LOOK} h-[30px] w-full px-2.5 font-mono text-meta`}
        />
      </label>
      <label className={FIELD_GROUP}>
        <span>Preview URL (optional)</span>
        <input
          type="text"
          placeholder="http://localhost:5173"
          value={previewUrl}
          autoComplete="off"
          spellCheck={false}
          onChange={(event) => {
            setPreviewUrl(event.target.value);
            if (error) setError(null);
          }}
          className={`${FIELD_LOOK} h-[30px] w-full px-2.5 font-mono text-meta`}
        />
      </label>
      <div className="flex items-center justify-between gap-2">
        <span className="text-faint font-medium text-ink-2">Scope</span>
        <Segmented
          label="Preset scope"
          size="sm"
          value={effectiveScope}
          options={SCOPE_OPTIONS}
          disabled={!canScopeToRepo}
          onChange={setScope}
        />
      </div>
      {error && (
        <p role="alert" className="m-0 text-faint text-ink-2">
          {error}
        </p>
      )}
      <div className="flex items-center justify-end gap-1.5 pt-0.5">
        <Button type="button" variant="ghost" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" variant="primary" size="sm">
          Save preset
        </Button>
      </div>
    </form>
  );
}

/** Popover menu for launching saved and built-in terminal presets in a new PTY tab. */
export function CodeTerminalPresets({
  workspaceRoot,
  disabled = false,
  onLaunch,
}: {
  workspaceRoot: string | null;
  disabled?: boolean;
  onLaunch: (preset: CodeTerminalPreset) => void;
}): ReactNode {
  const [open, setOpen] = useState(false);
  const [adding, setAdding] = useState(false);
  const { custom, builtIn, all } = useCodePresets(workspaceRoot);

  const handleOpenChange = (next: boolean) => {
    setOpen(next);
    if (!next) setAdding(false);
  };

  const launch = (preset: CodeTerminalPreset) => {
    setOpen(false);
    setAdding(false);
    onLaunch(preset);
  };

  return (
    <Popover open={open} onOpenChange={handleOpenChange}>
      <PopoverTrigger asChild>
        <Button type="button" variant="quiet" size="sm" disabled={disabled}>
          <Icon name="term" size="xs" />
          <span>Presets · {all.length}</span>
          <Icon name={open ? "chevu" : "down"} size="xs" />
        </Button>
      </PopoverTrigger>
      <PopoverContent
        aria-label="Terminal presets"
        align="end"
        side="bottom"
        className="flex max-h-(--radix-popover-content-available-height) w-[320px] flex-col overflow-hidden border border-hair-2"
      >
        <div className="flex max-h-[280px] min-h-0 flex-col gap-0.5 overflow-y-auto p-1.5">
          {custom.length > 0 && (
            <div className="flex flex-col gap-0.5">
              <div className="px-2 pt-1 pb-0.5 text-faint font-medium text-ink-3">
                Saved · {custom.length}
              </div>
              {custom.map((preset) => (
                <PresetRow
                  key={preset.id}
                  preset={preset}
                  onLaunch={launch}
                  onDelete={deleteCodePreset}
                />
              ))}
            </div>
          )}
          <div className="flex flex-col gap-0.5">
            <div className="px-2 pt-1 pb-0.5 text-faint font-medium text-ink-3">
              Quick launch · {builtIn.length}
            </div>
            {builtIn.map((preset) => (
              <PresetRow key={preset.id} preset={preset} onLaunch={launch} />
            ))}
          </div>
        </div>
        {adding ? (
          <NewPresetForm
            workspaceRoot={workspaceRoot}
            onCancel={() => setAdding(false)}
            onSaved={() => setAdding(false)}
          />
        ) : (
          <div className="border-t border-hair-2 bg-paper p-1.5">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="w-full"
              onClick={() => setAdding(true)}
            >
              <Icon name="plus" size="xs" />
              New preset
            </Button>
          </div>
        )}
      </PopoverContent>
    </Popover>
  );
}
