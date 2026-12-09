// Settings › Skills: browse, toggle, inspect, import, and remove skills.
import { type FormEvent, useState } from "react";
import type { SkillView } from "../../../contract/generated";
import { useSkillActions, useSkillRead, useSkills } from "../../api/skills";
import { Drawer } from "../../components/drawer";
import { Markdown } from "../../components/markdown";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Switch } from "../../components/ui/switch";
import { cn } from "../../lib/utils";
import { useOffline } from "../../store/reach";
import { SettingsFrame } from "./SettingsFrame";
import {
  Confirm,
  FIELD,
  Group,
  NOTE,
  NotReady,
  notSaved,
  OffNote,
  Row,
  ROWS,
  useOneChange,
} from "./settings-parts";

type OriginFilter = "all" | "personal" | "bundled";

const FILTERS: readonly (readonly [key: OriginFilter, label: string])[] = [
  ["all", "All"],
  ["personal", "Personal"],
  ["bundled", "Bundled"],
];

function encodeUtf8Base64(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary);
}

export function SkillsTab() {
  const read = useSkills();
  const offline = useOffline();
  const skills = read.data;
  return (
    <SettingsFrame tab="skills">
      {!skills ? (
        <NotReady failed={read.isError} onRetry={() => void read.refetch()} />
      ) : (
        <SkillsCatalog skills={skills} offline={offline} />
      )}
      {offline && skills && <OffNote waits="Changing skills waits" />}
    </SettingsFrame>
  );
}

function SkillsCatalog({ skills, offline }: { skills: readonly SkillView[]; offline: boolean }) {
  const actions = useSkillActions();
  const { one, locked } = useOneChange();
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<OriginFilter>("all");
  const [inspecting, setInspecting] = useState<string | null>(null);
  const [removing, setRemoving] = useState<SkillView | null>(null);
  const [importing, setImporting] = useState(false);

  const needle = query.trim().toLowerCase();
  const visible = skills.filter((skill) => {
    if (filter !== "all" && skill.origin !== filter) return false;
    if (!needle) return true;
    return (
      skill.name.toLowerCase().includes(needle) || skill.description.toLowerCase().includes(needle)
    );
  });

  async function toggle(skill: SkillView, next: boolean) {
    const done = await one(actions.setEnabled(skill.id, next));
    if (!done.ok) toast(notSaved(done.error, { refusals: true }));
  }

  async function confirmRemove(skill: SkillView) {
    const done = await one(actions.removeSkill(skill.id));
    if (!done.ok) {
      toast(notSaved(done.error, { refusals: true }));
      return;
    }
    setRemoving(null);
    if (inspecting === skill.id) setInspecting(null);
    toast(`Removed ${skill.name}.`);
  }

  return (
    <>
      <Group title="Installed skills" anchor="installed-skills">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="search"
              data-raw="field"
              aria-label="Filter skills"
              placeholder="Search skills…"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              className={cn(FIELD, "w-[220px]")}
            />
            <div role="group" aria-label="Skill source" className="flex items-center gap-1">
              {FILTERS.map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  data-raw="chip"
                  aria-pressed={filter === key}
                  onClick={() => setFilter(key)}
                  className={cn(
                    "cursor-pointer rounded-pill px-2.5 py-1 text-faint font-medium transition-colors",
                    filter === key ? "bg-ink text-paper" : "bg-paper-3 text-ink-2 hover:text-ink",
                  )}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
          <Button
            data-ui-anchor="import-skill"
            disabled={locked}
            onClick={() => setImporting(true)}
          >
            Import skill
          </Button>
        </div>
        {visible.length === 0 ? (
          <p className={NOTE}>
            {skills.length === 0 ? "No skills installed yet." : "No matching skills."}
          </p>
        ) : (
          <ul aria-label="Installed skills" className={ROWS}>
            {visible.map((skill) => (
              <Row
                key={skill.id}
                label={skill.name}
                title={skill.name}
                sub={skill.problem ? `${skill.description} (${skill.problem})` : skill.description}
              >
                <span className="rounded-pill bg-paper-3 px-2 py-0.5 text-faint text-ink-3">
                  {skill.origin === "personal" ? "Personal" : "Bundled"}
                </span>
                <Button variant="ghost" size="sm" onClick={() => setInspecting(skill.id)}>
                  Inspect
                </Button>
                {skill.origin === "personal" && (
                  <Button
                    variant="ghost"
                    size="sm"
                    disabled={locked}
                    onClick={() => setRemoving(skill)}
                  >
                    Remove
                  </Button>
                )}
                <Switch
                  label={`Enable ${skill.name}`}
                  on={skill.enabled}
                  disabled={locked}
                  onFlip={() => void toggle(skill, !skill.enabled)}
                />
              </Row>
            ))}
          </ul>
        )}
      </Group>

      {inspecting && (
        <InspectSkillDrawer
          skillId={inspecting}
          onClose={() => setInspecting(null)}
          onRemove={(skill) => setRemoving(skill)}
        />
      )}

      {importing && (
        <ImportSkillDrawer
          existing={skills}
          offline={offline}
          onClose={() => setImporting(false)}
          onImport={async (files, expectedVersion) => {
            const done = await one(actions.importSkill(files, expectedVersion));
            if (!done.ok) {
              toast(notSaved(done.error, { refusals: true }));
              return false;
            }
            toast("Imported skill.");
            setImporting(false);
            return true;
          }}
        />
      )}

      {removing && (
        <Confirm
          title="Remove skill?"
          keep="Keep it"
          go="Remove"
          going="Removing…"
          busy={locked}
          offline={offline}
          onKeep={() => setRemoving(null)}
          onGo={() => void confirmRemove(removing)}
        >
          <p className="m-0 text-body text-ink-2">
            Atlas will remove <strong>{removing.name}</strong> from your personal skills.
          </p>
        </Confirm>
      )}
    </>
  );
}

function InspectSkillDrawer({
  skillId,
  onClose,
  onRemove,
}: {
  skillId: string;
  onClose: () => void;
  onRemove: (skill: SkillView) => void;
}) {
  const read = useSkillRead(skillId);
  const skill = read.data;
  return (
    <Drawer
      title={skill ? skill.name : "Skill"}
      onClose={onClose}
      foot={
        <>
          {skill?.origin === "personal" && (
            <Button variant="deny" onClick={() => onRemove(skill)}>
              Remove
            </Button>
          )}
          <Button onClick={onClose}>Done</Button>
        </>
      }
    >
      {!skill ? (
        <NotReady failed={read.isError} onRetry={() => void read.refetch()} />
      ) : (
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center gap-2 text-faint text-ink-3">
            <span className="rounded-pill bg-paper-3 px-2 py-0.5">
              {skill.origin === "personal" ? "Personal" : "Bundled"}
            </span>
            <span className="wrap-anywhere">Version {skill.version}</span>
            <span>{skill.enabled ? "Enabled" : "Disabled"}</span>
          </div>
          {skill.problem && <p className="m-0 text-meta font-medium text-ink-2">{skill.problem}</p>}
          {skill.description && <p className="m-0 text-body text-ink-2">{skill.description}</p>}
          {skill.files.length > 0 && (
            <div className="flex flex-col gap-1">
              <h3 className="m-0 text-faint font-medium text-ink-3">Files</h3>
              <ul className="m-0 flex list-none flex-wrap gap-1.5 p-0 text-faint text-ink-2">
                {skill.files.map((file) => (
                  <li key={file} className="rounded-md bg-paper-3 px-2 py-0.5 font-mono">
                    {file}
                  </li>
                ))}
              </ul>
            </div>
          )}
          <div className="rounded-lg border border-hairline bg-paper-2 p-3 text-meta">
            <Markdown text={skill.content} />
          </div>
        </div>
      )}
    </Drawer>
  );
}

function ImportSkillDrawer({
  existing,
  offline,
  onClose,
  onImport,
}: {
  existing: readonly SkillView[];
  offline: boolean;
  onClose: () => void;
  onImport: (files: Record<string, string>, expectedVersion?: string | null) => Promise<boolean>;
}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [body, setBody] = useState("");
  const [saving, setSaving] = useState(false);

  const normalizedName = name.trim().toLowerCase();
  const canSave =
    !saving &&
    !offline &&
    /^[a-z0-9][a-z0-9-]{0,99}$/.test(normalizedName) &&
    description.trim().length > 0 &&
    body.trim().length > 0;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!canSave) return;
    setSaving(true);
    const markdown = [
      "---",
      `name: ${normalizedName}`,
      `description: ${description.trim()}`,
      "---",
      "",
      body.trim(),
      "",
    ].join("\n");
    const current = existing.find((skill) => skill.id === `personal:${normalizedName}`);
    await onImport({ "SKILL.md": encodeUtf8Base64(markdown) }, current?.version ?? null);
    setSaving(false);
  }

  return (
    <Drawer
      title="Import skill"
      onClose={onClose}
      foot={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" form="import-skill-form" variant="primary" disabled={!canSave}>
            {saving ? "Importing…" : "Import"}
          </Button>
        </>
      }
    >
      <form
        id="import-skill-form"
        onSubmit={(event) => void submit(event)}
        className="flex flex-col gap-3"
      >
        <label className="flex flex-col gap-1 text-meta text-ink-2">
          <span>Name</span>
          <input
            type="text"
            data-raw="field"
            placeholder="weekly-digest"
            value={name}
            onChange={(event) => setName(event.target.value)}
            className={cn(FIELD, "w-full")}
          />
          <span className="text-faint text-ink-3">Lowercase letters, numbers, and hyphens.</span>
        </label>
        <label className="flex flex-col gap-1 text-meta text-ink-2">
          <span>Description</span>
          <input
            type="text"
            data-raw="field"
            placeholder="Summarize unread client threads every Friday"
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            className={cn(FIELD, "w-full")}
          />
        </label>
        <label className="flex flex-col gap-1 text-meta text-ink-2">
          <span>Instructions</span>
          <textarea
            data-raw="field"
            rows={8}
            placeholder="Steps Atlas should follow when this skill applies…"
            value={body}
            onChange={(event) => setBody(event.target.value)}
            className={cn(FIELD, "w-full resize-y font-mono")}
          />
        </label>
      </form>
    </Drawer>
  );
}
