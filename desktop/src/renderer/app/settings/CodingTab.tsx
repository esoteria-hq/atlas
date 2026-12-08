// Settings > Coding: choose the default coding harness (Atlas's OpenCode, open-source Pi, or any
// locally installed open-source ACP harness) and manage custom ACP harnesses.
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
import { Chip } from "../../components/ui/chip";
import { useNavigator } from "../../store/nav";
import { SettingsFrame } from "./SettingsPage";
import {
  Confirm,
  FIELD,
  Group,
  NOTE,
  NotReady,
  ROWS,
  Row,
  notSaved,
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
  const selectedHarness = harnesses.find((item) => item.id === data.default_agent);

  return (
    <SettingsFrame tab="coding">
      <Group
        title="Default coding harness"
        sub="Atlas hands repository coding jobs to this harness when you do not name another."
      >
        <ul className={ROWS}>
          <Row
            title="Default harness"
            sub={selectedHarness?.summary ?? "Choose which coding harness Atlas uses by default."}
          >
            <select
              aria-label="Default coding harness"
              className={FIELD}
              value={data.default_agent}
              disabled={locked}
              onChange={(event) => void setDefault(event.target.value)}
            >
              {harnesses.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </Row>
          {data.has_cloud_computer && data.default_agent !== "atlas" && (
            <Row
              title="Where it runs"
              sub="Remembered location for this coding harness when you do not say where."
            >
              <select
                aria-label="Default run location"
                className={FIELD}
                value={data.default_place}
                disabled={locked}
                onChange={(event) =>
                  void setDefault(
                    data.default_agent,
                    event.target.value === "cloud_computer" ? "cloud_computer" : "mac",
                  )
                }
              >
                <option value="mac">This computer</option>
                <option value="cloud_computer">Cloud computer</option>
              </select>
            </Row>
          )}
        </ul>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className={NOTE}>
            {data.computer_connected
              ? `Connected to ${data.computer_name ?? "this computer"} for local sandboxed coding jobs.`
              : "Turn on Commands in Connectors to probe and run local coding harnesses on this computer."}
          </p>
          {!data.computer_connected && (
            <Button size="sm" variant="quiet" onClick={() => navigator.go("connectors")}>
              Open Connectors
            </Button>
          )}
        </div>
      </Group>

      <Group
        title="Available harnesses"
        sub="OpenCode and Pi are built in. Plug in any open-source Agent Client Protocol (ACP) CLI below."
        action={
          <Button size="sm" variant="primary" disabled={locked} onClick={openBlank}>
            Add ACP harness
          </Button>
        }
      >
        <ul className={ROWS}>
          {harnesses.map((item) => {
            const isDefault = item.id === data.default_agent;
            const stateNote =
              item.state_dirs && item.state_dirs.length > 0
                ? ` State folders: ${item.state_dirs.join(", ")}.`
                : "";
            return (
              <Row
                key={item.id}
                title={
                  <span className="inline-flex flex-wrap items-center gap-2">
                    <span>{item.name}</span>
                    {isDefault && <Chip tone="ink">Default</Chip>}
                  </span>
                }
                sub={`${item.summary}${stateNote}`}
              >
                {item.installed === true && <Chip tone="ok">Installed</Chip>}
                {item.installed === false && <Chip tone="plain">Not found</Chip>}
                {!isDefault && (
                  <Button
                    size="sm"
                    variant="quiet"
                    aria-label={`Use ${item.name} as default`}
                    disabled={locked}
                    onClick={() => void setDefault(item.id)}
                  >
                    Use as default
                  </Button>
                )}
                {item.removable && (
                  <>
                    <Button
                      size="sm"
                      variant="quiet"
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
              </Row>
            );
          })}
        </ul>
      </Group>

      {availablePresets.length > 0 && (
        <Group
          title="Open-source ACP presets"
          sub="Quick-fill an installed open-source coding agent that speaks Agent Client Protocol over stdio."
        >
          <ul className={ROWS}>
            {availablePresets.map((preset) => (
              <Row key={preset.id} title={preset.name} sub={preset.description}>
                <Button
                  size="sm"
                  variant="quiet"
                  aria-label={`Configure ${preset.name}`}
                  disabled={locked}
                  onClick={() => openPreset(preset)}
                >
                  Configure
                </Button>
              </Row>
            ))}
          </ul>
        </Group>
      )}

      {draft && (
        <Drawer
          title={draft.editing ? `Edit ${draft.name || draft.id}` : "Add ACP harness"}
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
            <p className="m-0 text-meta text-ink-2">
              Atlas runs your installed ACP binary inside the coding-job sandbox over JSON-RPC 2.0
              stdio. Protected folders such as .ssh, .aws, .config/gh, .claude, .codex, .pi and .env
              files stay blocked.
            </p>
            <ul className={ROWS}>
              <Row title="Name" sub="Display name shown in Settings and chat.">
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
              <Row title="ID" sub="Lowercase slug used as acp:<id> (letters, digits, hyphens).">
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
              <Row title="Command" sub="Executable name on PATH or absolute path.">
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
              <Row title="Arguments" sub="Space-separated flags passed to start ACP stdio mode.">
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
              <Row
                title="State folders"
                sub="Optional comma-separated dotfolders under home (for example .config/goose)."
              >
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
              <Row title="Default model" sub="Optional model id passed when starting this harness.">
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
          going="Removing..."
          busy={locked}
          offline={false}
          onKeep={() => setRemoving(null)}
          onGo={() => void confirmRemove()}
        >
          <p className="m-0 text-meta text-ink-2">
            Atlas stops offering {removing.name} for new coding jobs. If it was your default, Atlas
            returns to Atlas's coding agent. Existing job transcripts stay readable.
          </p>
        </Confirm>
      )}
    </SettingsFrame>
  );
}
