// Settings › Skills: browse, filter, inspect, toggle, import, and remove Atlas skills.
import { type ChangeEvent, useId, useState } from "react";
import type { SkillView } from "../../../contract/generated";
import { useSkillActions, useSkillRead, useSkills } from "../../api/skills";
import { Drawer } from "../../components/drawer";
import { Icon } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Switch } from "../../components/ui/switch";
import { Textarea } from "../../components/ui/textarea";
import { attempt } from "../../lib/attempt";
import { useOffline } from "../../store/reach";
import { SettingsFrame } from "./SettingsFrame";
import {
  Confirm,
  Group,
  NotReady,
  notSaved,
  OffNote,
  ROWS,
  Segmented,
  useOneChange,
} from "./settings-parts";

type SkillFilter = "all" | "personal" | "bundled" | "off";

const PAGE_SIZE = 25;

const FILTER_OPTIONS: readonly { value: SkillFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "personal", label: "Personal" },
  { value: "bundled", label: "Built-in" },
  { value: "off", label: "Off" },
];

function encodeUtf8Base64(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary);
}

function matchesFilter(skill: SkillView, filter: SkillFilter, query: string): boolean {
  if (filter === "personal" && skill.origin !== "personal") return false;
  if (filter === "bundled" && skill.origin === "personal") return false;
  if (filter === "off" && skill.enabled) return false;
  if (!query) return true;
  const hay = `${skill.name} ${skill.description} ${skill.connector ?? ""}`.toLowerCase();
  return hay.includes(query);
}

export function SkillsTab() {
  const read = useSkills();
  const actions = useSkillActions();
  const offline = useOffline();
  const { one, locked } = useOneChange();
  const [filter, setFilter] = useState<SkillFilter>("all");
  const [query, setQuery] = useState("");
  const [limit, setLimit] = useState(PAGE_SIZE);
  const [inspecting, setInspecting] = useState<string | null>(null);
  const [importing, setImporting] = useState(false);
  const [removing, setRemoving] = useState<SkillView | null>(null);

  const skills = read.data;
  const normalized = query.trim().toLowerCase();
  const filtered = (skills ?? []).filter((skill) => matchesFilter(skill, filter, normalized));
  const shown = filtered.slice(0, limit);
  const hidden = filtered.length - shown.length;
  const enabledCount = (skills ?? []).filter((skill) => skill.enabled).length;

  const flipSkill = async (skill: SkillView) => {
    const done = await one(actions.setEnabled(skill.id, !skill.enabled));
    if (!done.ok) toast(notSaved(done.error));
  };

  const confirmRemove = async () => {
    if (!removing) return;
    const target = removing;
    const done = await one(actions.removeSkill(target.id));
    if (!done.ok) {
      toast(notSaved(done.error));
      return;
    }
    if (inspecting === target.id) setInspecting(null);
    setRemoving(null);
    toast(`Removed ${target.name}.`);
  };

  return (
    <SettingsFrame
      tab="skills"
      action={
        <Button size="sm" variant="primary" disabled={offline} onClick={() => setImporting(true)}>
          Import skill
        </Button>
      }
    >
      {offline && <OffNote waits="Skill changes wait" />}
      {!skills ? (
        <NotReady failed={read.isError} onRetry={() => void read.refetch()} />
      ) : (
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex min-w-[200px] flex-1 items-center gap-2 rounded-[10px] bg-paper-3 px-3 py-1.5 shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
              <Icon name="search" size="xs" className="flex-none text-ink-3" />
              <input
                type="search"
                aria-label="Filter skills"
                value={query}
                onChange={(event) => {
                  setQuery(event.target.value);
                  setLimit(PAGE_SIZE);
                }}
                placeholder="Filter skills…"
                className="min-w-0 flex-1 border-0 bg-transparent text-meta text-ink outline-none placeholder:text-ink-3"
              />
            </div>
            <Segmented
              label="Filter skills by source"
              size="sm"
              value={filter}
              options={FILTER_OPTIONS}
              onChange={(next) => {
                setFilter(next);
                setLimit(PAGE_SIZE);
              }}
            />
          </div>

          <Group
            title="Installed"
            sub={`${enabledCount} enabled of ${skills.length}`}
            anchor="skills-list"
          >
            {filtered.length === 0 ? (
              <div className="rounded-sheet bg-paper-2 px-5 py-6 text-center text-meta text-ink-3 shadow-[inset_0_0_0_1px_var(--color-hair)]">
                No skills match that filter.
              </div>
            ) : (
              <ul aria-label="Skills" className={ROWS}>
                {shown.map((skill) => (
                  <SkillListRow
                    key={skill.id}
                    skill={skill}
                    open={inspecting === skill.id}
                    disabled={locked}
                    onToggleOpen={() => setInspecting(inspecting === skill.id ? null : skill.id)}
                    onFlip={() => void flipSkill(skill)}
                    onRemove={() => setRemoving(skill)}
                  />
                ))}
                {hidden > 0 && (
                  <li>
                    <button
                      type="button"
                      data-raw="row"
                      onClick={() => setLimit(limit + PAGE_SIZE)}
                      className="flex w-full cursor-pointer items-center justify-center gap-1 px-5 py-2.5 text-meta font-medium text-ink-3 hover:bg-paper hover:text-ink"
                    >
                      Show {Math.min(hidden, PAGE_SIZE)} more ({hidden} remaining)
                    </button>
                  </li>
                )}
              </ul>
            )}
          </Group>
        </div>
      )}

      {importing && (
        <ImportSkillDrawer
          offline={offline}
          onClose={() => setImporting(false)}
          onImported={() => {
            setImporting(false);
            toast("Imported skill.");
          }}
        />
      )}

      {removing && (
        <Confirm
          title={`Remove ${removing.name}?`}
          keep="Keep skill"
          go="Remove"
          going="Removing…"
          busy={locked}
          offline={offline}
          onKeep={() => setRemoving(null)}
          onGo={() => void confirmRemove()}
        >
          <p className="m-0 text-body text-ink-2">
            Atlas removes this personal skill from your profile. Built-in skills are never affected.
          </p>
        </Confirm>
      )}
    </SettingsFrame>
  );
}

function SkillListRow({
  skill,
  open,
  disabled,
  onToggleOpen,
  onFlip,
  onRemove,
}: {
  skill: SkillView;
  open: boolean;
  disabled: boolean;
  onToggleOpen: () => void;
  onFlip: () => void;
  onRemove: () => void;
}) {
  const personal = skill.origin === "personal";
  return (
    <li className="flex flex-col">
      <div className="flex min-h-[54px] items-center gap-3 px-5 py-3">
        <button
          type="button"
          data-raw="row"
          aria-expanded={open}
          onClick={onToggleOpen}
          className="flex min-w-0 flex-1 cursor-pointer items-start gap-2.5 text-left"
        >
          <span
            aria-hidden="true"
            className="mt-0.5 grid size-6 flex-none place-items-center rounded-[6px] bg-paper text-ink-2"
          >
            <Icon name="book" size="xs" />
          </span>
          <span className="flex min-w-0 flex-1 flex-col gap-0.5">
            <span className="flex flex-wrap items-center gap-1.5">
              <b className="truncate text-body font-medium text-ink">{skill.name}</b>
              <span className="rounded-full bg-paper px-2 py-0.5 text-[11px] font-medium text-ink-3">
                {personal ? "Personal" : "Built-in"}
              </span>
              {skill.connector && (
                <span className="rounded-full bg-paper px-2 py-0.5 text-[11px] text-ink-3">
                  {skill.connector}
                </span>
              )}
            </span>
            {skill.description && (
              <span className="line-clamp-2 text-faint text-ink-3">{skill.description}</span>
            )}
            {skill.problem && (
              <span className="text-faint font-medium text-ink">{skill.problem}</span>
            )}
          </span>
        </button>
        <div className="flex flex-none items-center gap-2">
          {personal && (
            <Button size="sm" variant="ghost" disabled={disabled} onClick={onRemove}>
              Remove
            </Button>
          )}
          <Switch on={skill.enabled} label={skill.name} disabled={disabled} onFlip={onFlip} />
        </div>
      </div>
      {open && <SkillInstructions id={skill.id} />}
    </li>
  );
}

function SkillInstructions({ id }: { id: string }) {
  const read = useSkillRead(id);
  return (
    <div className="border-t border-hair-2 bg-paper px-5 py-3 text-meta text-ink-2">
      {read.isPending ? (
        <p className="m-0 text-faint text-ink-3">Loading instructions…</p>
      ) : read.isError || !read.data ? (
        <p className="m-0 text-faint text-ink-3">Could not load this skill.</p>
      ) : (
        <div className="max-h-64 overflow-auto">
          <Markdown
            text={
              read.data.content.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n*/, "") || read.data.content
            }
          />
        </div>
      )}
    </div>
  );
}

function ImportSkillDrawer({
  offline,
  onClose,
  onImported,
}: {
  offline: boolean;
  onClose: () => void;
  onImported: () => void;
}) {
  const actions = useSkillActions();
  const pasteId = useId();
  const [content, setContent] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const onFile = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;
    setContent(await file.text());
    setError(null);
  };

  const submit = async () => {
    const trimmed = content.trim();
    if (!trimmed) {
      setError("Paste a SKILL.md document or choose a file first.");
      return;
    }
    setSaving(true);
    setError(null);
    const done = await attempt(actions.importSkill({ "SKILL.md": encodeUtf8Base64(trimmed) }));
    setSaving(false);
    if (!done.ok) {
      setError(notSaved(done.error, { refusals: true }));
      return;
    }
    onImported();
  };

  return (
    <Drawer
      title="Import skill"
      onClose={onClose}
      foot={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button
            variant="primary"
            disabled={saving || offline || !content.trim()}
            onClick={() => void submit()}
          >
            {saving ? "Importing…" : "Import"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <label className="flex flex-col gap-1.5 text-meta text-ink-2">
          <span>Choose a SKILL.md file</span>
          <input
            type="file"
            accept=".md,text/markdown,text/plain"
            onChange={(event) => void onFile(event)}
            className="text-faint text-ink-3 file:mr-3 file:rounded-[6px] file:border-0 file:bg-paper-3 file:px-3 file:py-1.5 file:text-meta file:font-medium file:text-ink"
          />
        </label>
        <div className="flex flex-col gap-1.5 text-meta text-ink-2">
          <label htmlFor={pasteId}>Or paste SKILL.md</label>
          <Textarea
            id={pasteId}
            aria-label="SKILL.md content"
            size="lines"
            rows={10}
            value={content}
            onChange={(event) => {
              setContent(event.target.value);
              setError(null);
            }}
            placeholder={
              "---\nname: my-skill\ndescription: What this skill helps Atlas do.\n---\n\n# Instructions"
            }
          />
        </div>
        {error && (
          <p role="alert" className="m-0 text-meta font-medium text-ink">
            {error}
          </p>
        )}
      </div>
    </Drawer>
  );
}
