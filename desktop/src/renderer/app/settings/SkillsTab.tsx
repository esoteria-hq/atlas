// Settings › Skills: browse, filter, toggle, inspect SKILL.md, and author new personal skills.
import { useState } from "react";
import type { SkillView } from "../../../contract/generated";
import {
  buildSkillMarkdown,
  encodeSkillBase64,
  useSkillActions,
  useSkillRead,
  useSkills,
} from "../../api/skills";
import { Drawer, DrawerField, DrawerText } from "../../components/drawer";
import { Icon } from "../../components/icon";
import { Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { SearchField } from "../../components/ui/search-field";
import { Switch } from "../../components/ui/switch";
import { SettingsFrame } from "./SettingsFrame";
import { Group, NotReady, notSaved, ROWS, Segmented, useOneChange } from "./settings-parts";

type OriginFilter = "all" | "personal" | "atlas" | "connectors";

const ORIGIN_OPTIONS: readonly { value: OriginFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "personal", label: "Personal" },
  { value: "atlas", label: "Atlas" },
  { value: "connectors", label: "Connectors" },
];

function originCategoryOf(skill: SkillView): Exclude<OriginFilter, "all"> {
  if (skill.origin === "personal") return "personal";
  if (skill.connector || skill.origin === "connector") return "connectors";
  return "atlas";
}

function originLabelOf(skill: SkillView): string {
  if (skill.origin === "personal") return "Personal";
  if (skill.connector) return skill.connector;
  return "Atlas";
}

export function SkillsTab() {
  const read = useSkills();
  const actions = useSkillActions();
  const { one, locked } = useOneChange();
  const [search, setSearch] = useState("");
  const [origin, setOrigin] = useState<OriginFilter>("all");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [newName, setNewName] = useState("");
  const [newDescription, setNewDescription] = useState("");
  const [newInstructions, setNewInstructions] = useState("");
  const [createError, setCreateError] = useState<string | null>(null);

  const selectedRead = useSkillRead(selectedId);

  const toggleSkill = async (skill: SkillView) => {
    const res = await one(actions.setEnabled(skill.id, !skill.enabled));
    if (!res.ok) {
      toast(notSaved(res.error, { refusals: true }));
      return;
    }
    toast(`${skill.enabled ? "Disabled" : "Enabled"} /${skill.name}.`);
  };

  const openNewDrawer = () => {
    setNewName("");
    setNewDescription("");
    setNewInstructions("");
    setCreateError(null);
    setCreating(true);
  };

  const saveNewSkill = async () => {
    const cleanName = newName.trim();
    const cleanDesc = newDescription.trim();
    if (!cleanName || !cleanDesc) {
      setCreateError("Enter both a skill name and a description.");
      return;
    }
    setCreateError(null);
    const markdown = buildSkillMarkdown(cleanName, cleanDesc, newInstructions);
    const res = await one(
      actions.importSkill({
        files: { "SKILL.md": encodeSkillBase64(markdown) },
      }),
    );
    if (!res.ok) {
      setCreateError(notSaved(res.error, { refusals: true }));
      return;
    }
    setCreating(false);
    toast(`Saved /${cleanName}.`);
  };

  if (!read.data) {
    return (
      <SettingsFrame tab="skills">
        <NotReady failed={read.isError} onRetry={() => void read.refetch()} />
      </SettingsFrame>
    );
  }

  const allSkills = read.data;
  const needle = search.trim().toLowerCase();
  const filtered = allSkills.filter((skill) => {
    if (origin !== "all" && originCategoryOf(skill) !== origin) return false;
    if (!needle) return true;
    return (
      skill.name.toLowerCase().includes(needle) ||
      skill.description.toLowerCase().includes(needle) ||
      (skill.connector ?? "").toLowerCase().includes(needle)
    );
  });

  const selectedSkill = selectedId
    ? (allSkills.find((skill) => skill.id === selectedId) ?? null)
    : null;

  return (
    <SettingsFrame
      tab="skills"
      action={
        <Button size="sm" variant="primary" disabled={locked} onClick={openNewDrawer}>
          <Icon name="plus" size="xs" />
          New skill
        </Button>
      }
    >
      <div className="flex flex-wrap items-center gap-3">
        <SearchField
          value={search}
          onValue={setSearch}
          placeholder="Search skills…"
          label="Search skills"
          className="min-w-[200px] flex-1"
        />
        <Segmented
          label="Skill origin"
          value={origin}
          options={ORIGIN_OPTIONS}
          size="sm"
          onChange={setOrigin}
        />
      </div>

      <Group
        title="Available skills"
        sub={`${filtered.length} ${filtered.length === 1 ? "skill" : "skills"}`}
      >
        {filtered.length === 0 ? (
          <div className="rounded-sheet bg-paper-2 px-5 py-6 text-meta text-ink-3 shadow-[inset_0_0_0_1px_var(--color-hair)]">
            {allSkills.length === 0
              ? "No skills installed yet. Create a personal skill to teach Atlas reusable workflows."
              : "No skills match your filter."}
          </div>
        ) : (
          <ul className={ROWS}>
            {filtered.map((skill) => (
              <li
                key={skill.id}
                className="flex min-h-[60px] flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 py-3"
              >
                <button
                  data-raw="row"
                  type="button"
                  onClick={() => setSelectedId(skill.id)}
                  className="flex min-w-[200px] flex-1 items-start gap-3 border-0 bg-transparent p-0 text-left"
                >
                  <span className="grid size-9 flex-none place-items-center rounded-inset bg-paper-3 text-ink-2">
                    <Icon name="book" size="s" />
                  </span>
                  <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-body font-medium text-ink">
                        /{skill.name}
                      </span>
                      <Chip>{originLabelOf(skill)}</Chip>
                    </span>
                    {skill.description && (
                      <span className="text-faint text-ink-3">{skill.description}</span>
                    )}
                    {skill.problem && (
                      <span className="text-faint text-ink-2">{skill.problem}</span>
                    )}
                  </span>
                </button>
                <div className="flex flex-none items-center gap-2">
                  <Switch
                    on={skill.enabled}
                    label={`Enable ${skill.name}`}
                    disabled={locked}
                    onFlip={() => void toggleSkill(skill)}
                  />
                </div>
              </li>
            ))}
          </ul>
        )}
      </Group>

      {selectedSkill && (
        <Drawer
          title={`/${selectedSkill.name}`}
          sub={
            <span className="flex items-center gap-2 text-faint text-ink-3">
              <span>{originLabelOf(selectedSkill)}</span>
              {selectedSkill.description && <span>· {selectedSkill.description}</span>}
            </span>
          }
          onClose={() => setSelectedId(null)}
          foot={
            <>
              <Switch
                on={selectedSkill.enabled}
                label={`Enable ${selectedSkill.name}`}
                disabled={locked}
                onFlip={() => void toggleSkill(selectedSkill)}
              />
              <span className="text-meta text-ink-2">
                {selectedSkill.enabled ? "Enabled" : "Disabled"}
              </span>
              <Button className="ml-auto" onClick={() => setSelectedId(null)}>
                Done
              </Button>
            </>
          }
        >
          {selectedRead.isError ? (
            <p role="alert" className="m-0 text-meta text-ink-2">
              Atlas couldn&apos;t read this skill&apos;s SKILL.md.
            </p>
          ) : !selectedRead.data ? (
            <Skeleton />
          ) : (
            <div className="flex flex-col gap-2">
              <span className="text-faint font-medium text-ink-3">SKILL.md</span>
              <pre
                aria-label="SKILL.md content"
                className="m-0 overflow-x-auto rounded-inset border border-hair bg-paper p-3 font-mono text-faint leading-relaxed whitespace-pre-wrap text-ink"
              >
                {selectedRead.data.content || "(Empty SKILL.md)"}
              </pre>
            </div>
          )}
        </Drawer>
      )}

      {creating && (
        <Drawer
          title="New skill"
          sub={<span className="text-faint text-ink-3">Saved as a personal SKILL.md</span>}
          onClose={() => {
            if (!locked) setCreating(false);
          }}
          foot={
            <>
              <Button disabled={locked} onClick={() => setCreating(false)}>
                Cancel
              </Button>
              <Button
                variant="primary"
                disabled={locked || !newName.trim() || !newDescription.trim()}
                onClick={() => void saveNewSkill()}
              >
                {locked ? "Saving…" : "Save skill"}
              </Button>
            </>
          }
        >
          <DrawerField
            label="Skill name"
            alone
            placeholder="code-review"
            value={newName}
            disabled={locked}
            onChange={(event) => setNewName(event.target.value)}
          />
          <DrawerField
            label="Description"
            alone
            placeholder="When Atlas should apply this skill"
            value={newDescription}
            disabled={locked}
            onChange={(event) => setNewDescription(event.target.value)}
          />
          <DrawerText
            label="Instructions (SKILL.md)"
            rows={8}
            placeholder="Write the step-by-step instructions Atlas and coding harnesses should follow…"
            value={newInstructions}
            disabled={locked}
            onChange={(event) => setNewInstructions(event.target.value)}
          />
          {createError && (
            <p role="alert" className="m-0 text-meta text-ink-2">
              {createError}
            </p>
          )}
        </Drawer>
      )}
    </SettingsFrame>
  );
}
