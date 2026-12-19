// Add, customize, or edit a custom open-source ACP coding harness in Settings > Coding.
import type { CodingHarnessItem, CodingHarnessPreset } from "../../../contract/generated";
import { Drawer } from "../../components/drawer";
import { Button } from "../../components/ui/button";
import { FIELD, Row, ROWS } from "./settings-parts";

export interface DraftHarness {
  editing: boolean;
  idTouched: boolean;
  id: string;
  name: string;
  command: string;
  args: string;
  stateDirs: string;
  model: string;
}

export const EMPTY_DRAFT: DraftHarness = {
  editing: false,
  idTouched: false,
  id: "",
  name: "",
  command: "",
  args: "",
  stateDirs: "",
  model: "",
};

export function slugifyHarnessId(name: string): string {
  return name
    .toLowerCase()
    .replace(/[^a-z0-9-]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 32);
}

export function draftFromPreset(preset: CodingHarnessPreset): DraftHarness {
  return {
    editing: false,
    idTouched: true,
    id: preset.id,
    name: preset.name,
    command: preset.command,
    args: (preset.args ?? []).join(" "),
    stateDirs: (preset.state_dirs ?? []).join(", "),
    model: "",
  };
}

export function draftFromHarness(item: CodingHarnessItem): DraftHarness {
  return {
    editing: true,
    idTouched: true,
    id: item.slug ?? item.id.replace(/^acp:/, ""),
    name: item.name,
    command: item.command,
    args: (item.args ?? []).join(" "),
    stateDirs: (item.state_dirs ?? []).join(", "),
    model: item.model ?? "",
  };
}

export function CodingHarnessDrawer({
  draft,
  availablePresets,
  locked,
  error,
  onChange,
  onPickPreset,
  onSave,
  onClose,
}: {
  draft: DraftHarness;
  availablePresets: readonly CodingHarnessPreset[];
  locked: boolean;
  error: string | null;
  onChange: (next: DraftHarness) => void;
  onPickPreset: (preset: CodingHarnessPreset) => void;
  onSave: () => void;
  onClose: () => void;
}) {
  return (
    <Drawer
      title={draft.editing ? `Edit ${draft.name || draft.id}` : "Add coding harness"}
      onClose={() => {
        if (!locked) onClose();
      }}
      foot={
        <>
          <Button disabled={locked} onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={locked} onClick={onSave}>
            Save harness
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        {!draft.editing && availablePresets.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-faint font-medium text-ink-3">Quick fill:</span>
            {availablePresets.map((preset) => (
              <Button
                key={preset.id}
                type="button"
                size="sm"
                variant="quiet"
                disabled={locked}
                onClick={() => onPickPreset(preset)}
              >
                {preset.name}
              </Button>
            ))}
          </div>
        )}
        <ul className={ROWS}>
          <Row title="Name">
            <input
              aria-label="Harness name"
              className={FIELD}
              placeholder="Goose"
              value={draft.name}
              disabled={locked}
              onChange={(event) => {
                const nextName = event.target.value;
                onChange({
                  ...draft,
                  name: nextName,
                  id: draft.editing || draft.idTouched ? draft.id : slugifyHarnessId(nextName),
                });
              }}
            />
          </Row>
          <Row title="ID">
            <input
              aria-label="Harness ID"
              className={FIELD}
              placeholder="goose"
              value={draft.id}
              disabled={locked || draft.editing}
              onChange={(event) => onChange({ ...draft, id: event.target.value, idTouched: true })}
            />
          </Row>
          <Row title="Command">
            <input
              aria-label="Harness command"
              className={FIELD}
              placeholder="goose"
              value={draft.command}
              disabled={locked}
              onChange={(event) => onChange({ ...draft, command: event.target.value })}
            />
          </Row>
          <Row title="Arguments">
            <input
              aria-label="Harness arguments"
              className={FIELD}
              placeholder="acp"
              value={draft.args}
              disabled={locked}
              onChange={(event) => onChange({ ...draft, args: event.target.value })}
            />
          </Row>
          <Row title="State folders">
            <input
              aria-label="Harness state folders"
              className={FIELD}
              placeholder=".config/goose"
              value={draft.stateDirs}
              disabled={locked}
              onChange={(event) => onChange({ ...draft, stateDirs: event.target.value })}
            />
          </Row>
          <Row title="Default model">
            <input
              aria-label="Harness default model"
              className={FIELD}
              placeholder="Optional"
              value={draft.model}
              disabled={locked}
              onChange={(event) => onChange({ ...draft, model: event.target.value })}
            />
          </Row>
        </ul>
        {error && (
          <p role="alert" className="m-0 px-1 text-meta text-ink-2">
            {error}
          </p>
        )}
      </div>
    </Drawer>
  );
}
