// Settings › Coding: single unified harness picker with inline run location and quick-add drawer.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type {
  CodingHarnessesView,
  CodingHarnessItem,
  CodingHarnessPreset,
  CodingJobPlace,
} from "../../../contract/generated";
import type { AlreadyDone } from "../../../shared/engine-client";
import { CODING_HARNESSES, codingHarnessesQuery } from "../../api/coding-harnesses";
import { useEngine } from "../../api/engine-context";
import { Drawer } from "../../components/drawer";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import { SettingsFrame } from "./SettingsFrame";
import {
  BOX,
  Confirm,
  FIELD,
  Group,
  NotReady,
  notSaved,
  Row,
  ROWS,
  Segmented,
  StatusDot,
  useOneChange,
} from "./settings-parts";

interface DraftHarness {
  editing: boolean;
  id: string;
  name: string;
  command: string;
  args: string;
  stateDirs: string;
  model: string;
}

const EMPTY_DRAFT: DraftHarness = {
  editing: false,
  id: "",
  name: "",
  command: "",
  args: "",
  stateDirs: "",
  model: "",
};

const PLACE_OPTIONS: readonly { value: CodingJobPlace; label: string }[] = [
  { value: "mac", label: "Local" },
  { value: "cloud_computer", label: "Cloud" },
];

function parseSpaceList(text: string): string[] {
  return text.trim().split(/\s+/).filter(Boolean);
}

function parseCommaList(text: string): string[] {
  return text
    .split(",")
    .map((part) => part.trim())
    .filter(Boolean);
}

function slugify(name: string): string {
  return name
    .toLowerCase()
    .replace(/[^a-z0-9-]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 32);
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

  const fillPreset = (preset: CodingHarnessPreset) => {
    setDraftError(null);
    setDraft({
      editing: false,
      id: preset.id,
      name: preset.name,
      command: preset.command,
      args: (preset.args ?? []).join(" "),
      stateDirs: (preset.state_dirs ?? []).join(", "),
      model: "",
    });
  };

  const openEdit = (item: CodingHarnessItem) => {
    setDraftError(null);
    setDraft({
      editing: true,
      id: item.slug ?? item.id.replace(/^acp:/, ""),
      name: item.name,
      command: item.command,
      args: (item.args ?? []).join(" "),
      stateDirs: (item.state_dirs ?? []).join(", "),
      model: item.model ?? "",
    });
  };

  const saveDraft = async () => {
    if (!draft) return;
    setDraftError(null);
    const id = (draft.id || slugify(draft.name)).trim();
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
        <div className={BOX}>
          {harnesses.map((item) => {
            const isDefault = item.id === data.default_agent;
            const detail = item.model || item.command || item.summary;
            return (
              <div
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-3 px-4 py-3"
              >
                <button
                  data-raw="row"
                  type="button"
                  role="radio"
                  aria-checked={isDefault}
                  aria-label={`Use ${item.name} as default`}
                  disabled={locked}
                  onClick={() => !isDefault && void setDefault(item.id)}
                  className="flex min-w-0 flex-1 items-center gap-3 border-0 bg-transparent p-0 text-left disabled:opacity-60"
                >
                  <span
                    aria-hidden="true"
                    className={cn(
                      "flex size-4 flex-none items-center justify-center rounded-full border-[1.5px]",
                      isDefault ? "border-ink" : "border-ink-4",
                    )}
                  >
                    {isDefault && <span className="size-2 rounded-full bg-ink" />}
                  </span>
                  <span className="flex min-w-0 flex-col gap-0.5">
                    <span className="text-body font-medium text-ink">{item.name}</span>
                    {detail && (
                      <span className="truncate font-mono text-faint text-ink-3">{detail}</span>
                    )}
                  </span>
                </button>
                <div className="flex items-center gap-2">
                  {item.installed === true && <StatusDot tone="ok">Ready</StatusDot>}
                  {item.installed === false && <StatusDot tone="muted">Not found</StatusDot>}
                  {item.removable && (
                    <>
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={`Edit ${item.name}`}
                        disabled={locked}
                        onClick={() => openEdit(item)}
                      >
                        Edit
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={`Remove ${item.name}`}
                        disabled={locked}
                        onClick={() => setRemoving(item)}
                      >
                        Remove
                      </Button>
                    </>
                  )}
                </div>
              </div>
            );
          })}
        </div>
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

      {draft && (
        <Drawer
          title={draft.editing ? `Edit ${draft.name || draft.id}` : "Add coding harness"}
          onClose={() => setDraft(null)}
          foot={
            <>
              <Button onClick={() => setDraft(null)}>Cancel</Button>
              <Button variant="primary" disabled={locked} onClick={() => void saveDraft()}>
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
                    onClick={() => fillPreset(preset)}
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
                    setDraft((current) =>
                      current
                        ? {
                            ...current,
                            name: nextName,
                            id: current.editing ? current.id : current.id || slugify(nextName),
                          }
                        : null,
                    );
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
                  onChange={(event) =>
                    setDraft((current) => (current ? { ...current, id: event.target.value } : null))
                  }
                />
              </Row>
              <Row title="Command">
                <input
                  aria-label="Harness command"
                  className={FIELD}
                  placeholder="goose"
                  value={draft.command}
                  disabled={locked}
                  onChange={(event) =>
                    setDraft((current) =>
                      current ? { ...current, command: event.target.value } : null,
                    )
                  }
                />
              </Row>
              <Row title="Arguments">
                <input
                  aria-label="Harness arguments"
                  className={FIELD}
                  placeholder="acp"
                  value={draft.args}
                  disabled={locked}
                  onChange={(event) =>
                    setDraft((current) =>
                      current ? { ...current, args: event.target.value } : null,
                    )
                  }
                />
              </Row>
              <Row title="State folders">
                <input
                  aria-label="Harness state folders"
                  className={FIELD}
                  placeholder=".config/goose"
                  value={draft.stateDirs}
                  disabled={locked}
                  onChange={(event) =>
                    setDraft((current) =>
                      current ? { ...current, stateDirs: event.target.value } : null,
                    )
                  }
                />
              </Row>
              <Row title="Default model">
                <input
                  aria-label="Harness default model"
                  className={FIELD}
                  placeholder="Optional"
                  value={draft.model}
                  disabled={locked}
                  onChange={(event) =>
                    setDraft((current) =>
                      current ? { ...current, model: event.target.value } : null,
                    )
                  }
                />
              </Row>
            </ul>
            {draftError && (
              <p role="alert" className="m-0 px-1 text-meta text-ink-2">
                {draftError}
              </p>
            )}
          </div>
        </Drawer>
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
