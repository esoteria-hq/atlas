// Settings › Coding: default harness selector, inline run location, and open-source ACP catalog.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type {
  CodingHarnessesView,
  CodingHarnessItem,
  CodingHarnessKind,
  CodingHarnessPreset,
  CodingJobPlace,
} from "../../../contract/generated";
import type { AlreadyDone } from "../../../shared/engine-client";
import { CODING_HARNESSES, codingHarnessesQuery } from "../../api/coding-harnesses";
import { useEngine } from "../../api/engine-context";
import { Icon, type IconName } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import {
  CodingHarnessDrawer,
  type DraftHarness,
  draftFromHarness,
  draftFromPreset,
  EMPTY_DRAFT,
  slugifyHarnessId,
} from "./CodingHarnessDrawer";
import { SettingsFrame } from "./SettingsFrame";
import {
  Commands,
  Confirm,
  Group,
  NotReady,
  notSaved,
  ROWS,
  Segmented,
  StatusDot,
  useOneChange,
} from "./settings-parts";

const PLACE_OPTIONS: readonly { value: CodingJobPlace; label: string }[] = [
  { value: "mac", label: "Local" },
  { value: "cloud_computer", label: "Cloud" },
];

const HARNESS_ICON: Record<CodingHarnessKind, IconName> = {
  atlas: "spark",
  pi: "term",
  acp: "term",
  claude_code: "computer",
  codex: "computer",
};

function harnessChips(item: CodingHarnessItem): string[] {
  switch (item.kind) {
    case "pi":
      return ["Auto-installed", "Model relay"];
    case "atlas":
      return ["Built-in", "Model relay"];
    case "acp":
      return item.model ? ["ACP", item.model] : ["ACP"];
    case "claude_code":
    case "codex":
      return ["Local CLI"];
    default: {
      const _exhaustive: never = item.kind;
      return _exhaustive;
    }
  }
}

function commandLine(command: string, args?: string[]): string {
  return [command, ...(args ?? [])].filter(Boolean).join(" ");
}

function installHintWords(hint: string): string {
  return hint.includes("`") ? `Install: ${hint}` : `Install: \`${hint}\``;
}

function parseSpaceList(text: string): string[] {
  return text.trim().split(/\s+/).filter(Boolean);
}

function parseCommaList(text: string): string[] {
  return text
    .split(",")
    .map((part) => part.trim())
    .filter(Boolean);
}

function ConfiguredHarnessRow({
  item,
  isDefault,
  locked,
  onSelect,
  onEdit,
  onRemove,
}: {
  item: CodingHarnessItem;
  isDefault: boolean;
  locked: boolean;
  onSelect: (id: string) => void;
  onEdit: (item: CodingHarnessItem) => void;
  onRemove: (item: CodingHarnessItem) => void;
}) {
  const chips = harnessChips(item);
  const cmd = commandLine(item.command, item.args);
  return (
    <li
      role="none"
      aria-current={isDefault ? "true" : undefined}
      className="flex min-h-[60px] flex-col gap-2 px-5 py-3.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2.5">
        <button
          data-raw="row"
          type="button"
          role="radio"
          aria-checked={isDefault}
          aria-label={`Use ${item.name} as default`}
          disabled={locked}
          onClick={() => !isDefault && onSelect(item.id)}
          className="flex min-w-[220px] flex-1 items-center gap-3.5 border-0 bg-transparent p-0 text-left disabled:opacity-60"
        >
          <span
            aria-hidden="true"
            className={cn(
              "flex size-4 flex-none items-center justify-center rounded-full border-[1.5px] transition-colors",
              isDefault ? "border-ink" : "border-ink-4",
            )}
          >
            {isDefault && <span className="size-2 rounded-full bg-ink" />}
          </span>
          <span className="grid size-9 flex-none place-items-center rounded-inset bg-paper-3 text-ink-2">
            <Icon name={HARNESS_ICON[item.kind]} />
          </span>
          <span className="flex min-w-0 flex-1 flex-col gap-0.5">
            <span className="flex flex-wrap items-center gap-2">
              <span className="text-body font-medium text-ink">{item.name}</span>
              {chips.map((label) => (
                <Chip key={label}>{label}</Chip>
              ))}
            </span>
            {item.summary && <span className="text-faint text-ink-3">{item.summary}</span>}
            {cmd && <span className="truncate font-mono text-faint text-ink-3">{cmd}</span>}
          </span>
        </button>
        <div className="flex flex-wrap items-center gap-2">
          {item.installed === true && <StatusDot tone="ok">Ready</StatusDot>}
          {item.installed === false && <StatusDot tone="muted">Not found</StatusDot>}
          {isDefault && (
            <span className="flex items-center gap-1 text-meta font-medium text-ink">
              <Icon name="check" size="s" />
              In use
            </span>
          )}
          {item.removable && (
            <>
              <Button
                size="sm"
                variant="ghost"
                aria-label={`Edit ${item.name}`}
                disabled={locked}
                onClick={() => onEdit(item)}
              >
                Edit
              </Button>
              <Button
                size="sm"
                variant="ghost"
                aria-label={`Remove ${item.name}`}
                disabled={locked}
                onClick={() => onRemove(item)}
              >
                Remove
              </Button>
            </>
          )}
        </div>
      </div>
      {item.installed === false && item.install_hint && (
        <div className="pl-[68px] text-faint text-ink-2 [overflow-wrap:anywhere]">
          <Commands words={installHintWords(item.install_hint)} />
        </div>
      )}
    </li>
  );
}

function CatalogPresetRow({
  preset,
  locked,
  onCustomize,
  onAdd,
}: {
  preset: CodingHarnessPreset;
  locked: boolean;
  onCustomize: (preset: CodingHarnessPreset) => void;
  onAdd: (preset: CodingHarnessPreset) => void;
}) {
  const cmd = commandLine(preset.command, preset.args);
  return (
    <li className="flex min-h-[60px] flex-wrap items-center justify-between gap-x-4 gap-y-2.5 px-5 py-3.5">
      <div className="flex min-w-[220px] flex-1 items-center gap-3.5">
        <span className="grid size-9 flex-none place-items-center rounded-inset bg-paper-3 text-ink-2">
          <Icon name="plug" />
        </span>
        <div className="flex min-w-0 flex-1 flex-col gap-0.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-body font-medium text-ink">{preset.name}</span>
            <Chip>ACP</Chip>
            {preset.installed === true && <StatusDot tone="ok">Installed</StatusDot>}
          </div>
          {preset.description && (
            <span className="text-faint text-ink-3">{preset.description}</span>
          )}
          {cmd && <span className="truncate font-mono text-faint text-ink-3">{cmd}</span>}
          {preset.installed !== true && preset.install_hint && (
            <span className="text-faint text-ink-3 [overflow-wrap:anywhere]">
              <Commands words={installHintWords(preset.install_hint)} />
            </span>
          )}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          variant="ghost"
          aria-label={`Customize ${preset.name}`}
          disabled={locked}
          onClick={() => onCustomize(preset)}
        >
          Customize
        </Button>
        <Button
          size="sm"
          variant="quiet"
          aria-label={`Add ${preset.name}`}
          disabled={locked}
          onClick={() => onAdd(preset)}
        >
          Add
        </Button>
      </div>
    </li>
  );
}

export function CodingTab() {
  const engine = useEngine();
  const navigator = useNavigator();
  const queries = useQueryClient();
  const offline = useOffline();
  const read = useQuery(codingHarnessesQuery(engine));
  const { one, locked } = useOneChange();
  const [draft, setDraft] = useState<DraftHarness | null>(null);
  const [draftError, setDraftError] = useState<string | null>(null);
  const [removing, setRemoving] = useState<CodingHarnessItem | null>(null);

  const data = read.data;

  const updateView = (next: CodingHarnessesView | AlreadyDone) => {
    if ("default_agent" in next) {
      queries.setQueryData(CODING_HARNESSES, next);
      return next;
    }
    void queries.invalidateQueries({ queryKey: CODING_HARNESSES });
    return null;
  };

  const setDefault = async (agent: string, place?: CodingJobPlace | null) => {
    const res = await one(
      engine.once("coding_harness.set_default", {
        agent,
        ...(place ? { place } : {}),
      }),
    );
    if (!res.ok) {
      toast(notSaved(res.error, { refusals: true }));
      return;
    }
    const updated = updateView(res.value);
    const chosen = updated?.harnesses?.find((each) => each.id === updated.default_agent);
    toast(chosen ? `Default coding harness set to ${chosen.name}.` : "Coding settings saved.");
  };

  const openBlank = () => {
    setDraftError(null);
    setDraft(EMPTY_DRAFT);
  };

  const openPreset = (preset: CodingHarnessPreset) => {
    setDraftError(null);
    setDraft(draftFromPreset(preset));
  };

  const openEdit = (item: CodingHarnessItem) => {
    setDraftError(null);
    setDraft(draftFromHarness(item));
  };

  const quickAddPreset = async (preset: CodingHarnessPreset) => {
    const res = await one(
      engine.once("coding_harness.save", {
        id: preset.id,
        name: preset.name,
        command: preset.command,
        args: preset.args ?? [],
        state_dirs: preset.state_dirs ?? [],
        model: null,
      }),
    );
    if (!res.ok) {
      toast(notSaved(res.error, { refusals: true }));
      return;
    }
    updateView(res.value);
    toast(`Added ${preset.name}.`);
  };

  const saveDraft = async () => {
    if (!draft) return;
    setDraftError(null);
    const id = (draft.id || slugifyHarnessId(draft.name)).trim();
    const res = await one(
      engine.once("coding_harness.save", {
        id,
        name: draft.name.trim(),
        command: draft.command.trim(),
        args: parseSpaceList(draft.args),
        state_dirs: parseCommaList(draft.stateDirs),
        model: draft.model.trim() || null,
      }),
    );
    if (!res.ok) {
      setDraftError(notSaved(res.error, { refusals: true }));
      return;
    }
    updateView(res.value);
    setDraft(null);
    toast(`Saved ${draft.name.trim() || id}.`);
  };

  const confirmRemove = async () => {
    if (!removing) return;
    const target = removing;
    const res = await one(
      engine.once("coding_harness.remove", {
        id: target.slug ?? target.id,
      }),
    );
    if (!res.ok) {
      toast(notSaved(res.error, { refusals: true }));
      return;
    }
    updateView(res.value);
    setRemoving(null);
    toast(`Removed ${target.name}.`);
  };

  if (!data) {
    return (
      <SettingsFrame tab="coding">
        <NotReady failed={read.isError} onRetry={() => void read.refetch()} />
      </SettingsFrame>
    );
  }

  const harnesses = data.harnesses ?? [];
  const configuredSlugs = new Set(harnesses.flatMap((item) => (item.slug ? [item.slug] : [])));
  const availablePresets = (data.presets ?? []).filter((preset) => !configuredSlugs.has(preset.id));

  return (
    <SettingsFrame
      tab="coding"
      action={
        <>
          {data.has_cloud_computer && data.default_agent !== "atlas" && (
            <Segmented
              label="Default run location"
              value={data.default_place === "cloud_computer" ? "cloud_computer" : "mac"}
              options={PLACE_OPTIONS}
              size="sm"
              disabled={locked}
              onChange={(place) => void setDefault(data.default_agent, place)}
            />
          )}
          <Button size="sm" variant="primary" disabled={locked} onClick={openBlank}>
            Add harness
          </Button>
        </>
      }
    >
      <Group title="Default harness">
        <ul role="radiogroup" aria-label="Default coding harness" className={ROWS}>
          {harnesses.map((item) => (
            <ConfiguredHarnessRow
              key={item.id}
              item={item}
              isDefault={item.id === data.default_agent}
              locked={locked}
              onSelect={(id) => void setDefault(id)}
              onEdit={openEdit}
              onRemove={setRemoving}
            />
          ))}
        </ul>
        {!data.computer_connected && (
          <div className="flex items-center justify-between gap-2 px-1">
            <span className="text-faint text-ink-3">
              Turn on Commands in Connectors to run local harnesses.
            </span>
            <Button size="sm" variant="quiet" onClick={() => navigator.go("connectors")}>
              Open Connectors
            </Button>
          </div>
        )}
      </Group>

      {availablePresets.length > 0 && (
        <Group
          title="More coding agents"
          sub="Open-source ACP agents that work with Atlas's model or your own keys."
        >
          <ul className={ROWS}>
            {availablePresets.map((preset) => (
              <CatalogPresetRow
                key={preset.id}
                preset={preset}
                locked={locked}
                onCustomize={openPreset}
                onAdd={(picked) => void quickAddPreset(picked)}
              />
            ))}
          </ul>
        </Group>
      )}

      {draft && (
        <CodingHarnessDrawer
          draft={draft}
          availablePresets={availablePresets}
          locked={locked}
          error={draftError}
          onChange={setDraft}
          onPickPreset={openPreset}
          onSave={() => void saveDraft()}
          onClose={() => {
            if (!locked) setDraft(null);
          }}
        />
      )}

      {removing && (
        <Confirm
          title={`Remove ${removing.name}?`}
          keep="Keep it"
          go="Remove harness"
          going="Removing…"
          busy={locked}
          offline={offline}
          onKeep={() => setRemoving(null)}
          onGo={() => void confirmRemove()}
        >
          <p className="m-0 text-meta text-ink-2">
            Atlas stops offering {removing.name} for new coding jobs. Existing transcripts stay
            readable.
          </p>
        </Confirm>
      )}
    </SettingsFrame>
  );
}
