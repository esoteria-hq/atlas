// Skills tab inside Plugins: Personal, Built-in, and Role workflow skills (auto-loaded connector
// and internal runtime files stay out of the way).
import { type FormEvent, useState } from "react";
import type { SkillKind, SkillView } from "../../../contract/generated";
import { failureWords } from "../../api";
import { useSkillActions, useSkillRead, useSkills } from "../../api/skills";
import { Drawer, DrawerField, DrawerText } from "../../components/drawer";
import { actsOnReturn } from "../../components/fresh-press-guard";
import { Icon } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { Empty, ReadFailed, Skeleton, Tabs } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { SearchField } from "../../components/ui/search-field";
import { Switch } from "../../components/ui/switch";
import { attempt } from "../../lib/attempt";
import { useOffline } from "../../store/reach";
import { CATALOG_GRID, FactRows, PanelGroup } from "../connectors";

type SkillScope = "all" | "personal" | "builtin" | "template";

const INITIAL_GROUP_LIMIT = 18;

function skillKindOf(skill: SkillView): SkillKind {
  if (skill.kind) return skill.kind;
  if (skill.origin === "personal") return "personal";
  if (skill.connector) return "connector";
  return "builtin";
}

export function isUserFacingSkill(skill: SkillView): boolean {
  const kind = skillKindOf(skill);
  return kind === "personal" || kind === "builtin" || kind === "template";
}

function displayTitle(name: string): string {
  const words = name.replaceAll("-", " ").trim();
  return words ? words.slice(0, 1).toUpperCase() + words.slice(1) : name;
}

function skillInitials(name: string): string {
  const parts = name.split("-").filter(Boolean);
  if (parts.length >= 2) return ((parts[0]?.[0] ?? "") + (parts[1]?.[0] ?? "")).toUpperCase();
  return name.slice(0, 2).toUpperCase() || "SK";
}

function matchesSkill(skill: SkillView, query: string): boolean {
  const q = query.trim().toLowerCase().replace(/^\//, "");
  if (!q) return true;
  return (
    skill.name.toLowerCase().includes(q) ||
    skill.description.toLowerCase().includes(q) ||
    (skill.category ?? "").toLowerCase().includes(q)
  );
}

export function SkillsTab({
  onOpenTeammates,
  onOpenConnectors,
}: {
  onOpenTeammates: () => void;
  onOpenConnectors: () => void;
}) {
  const read = useSkills();
  const [scope, setScope] = useState<SkillScope>("all");
  const [category, setCategory] = useState("all");
  const [find, setFind] = useState("");
  const [inspectingId, setInspectingId] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  const allSkills = (read.data ?? []).filter(isUserFacingSkill);
  const personalAll = allSkills.filter((s) => skillKindOf(s) === "personal");
  const builtinAll = allSkills.filter((s) => skillKindOf(s) === "builtin");
  const templateAll = allSkills.filter((s) => skillKindOf(s) === "template");

  const templateCategories = Array.from(
    new Set(templateAll.map((s) => s.category).filter((c): c is string => Boolean(c))),
  ).sort();

  const filtered = allSkills.filter((skill) => {
    const kind = skillKindOf(skill);
    if (scope !== "all" && kind !== scope) return false;
    if (scope === "template" && category !== "all" && skill.category !== category) return false;
    return matchesSkill(skill, find);
  });

  const inspecting = inspectingId ? (allSkills.find((s) => s.id === inspectingId) ?? null) : null;

  if (read.isPending && !read.data) {
    return <Skeleton rows={9} height={56} columns={3} />;
  }
  if (read.isError && !read.data) {
    return (
      <ReadFailed what="your skills" busy={read.isFetching} onRetry={() => void read.refetch()} />
    );
  }

  const allSections: readonly {
    key: Exclude<SkillScope, "all">;
    title: string;
    note: string;
    items: SkillView[];
  }[] = [
    {
      key: "personal",
      title: "Your skills",
      note: "Imported, written, or taught to Atlas",
      items: filtered.filter((s) => skillKindOf(s) === "personal"),
    },
    {
      key: "builtin",
      title: "Built-in",
      note: "Always-ready core capabilities for briefs, docs, research, and everyday work",
      items: filtered.filter((s) => skillKindOf(s) === "builtin"),
    },
    {
      key: "template",
      title: "Workflows by role",
      note: "Specialized playbooks bundled with specialist teammates",
      items: filtered.filter((s) => skillKindOf(s) === "template"),
    },
  ];
  const sections = allSections.filter((sec) => sec.items.length > 0);

  return (
    <div className="@container flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Tabs
          label="Skill groups"
          look="keys"
          fold={false}
          tabs={[
            { key: "all", label: "All", count: allSkills.length },
            { key: "personal", label: "Your skills", count: personalAll.length },
            { key: "builtin", label: "Built-in", count: builtinAll.length },
            ...(templateAll.length > 0
              ? [{ key: "template" as const, label: "Workflows", count: templateAll.length }]
              : []),
          ]}
          current={scope}
          onPick={(next) => {
            setScope(next);
            setCategory("all");
          }}
        />
        <SearchField
          value={find}
          onValue={setFind}
          placeholder="Find a skill or /command"
          label="Search skills"
          type="search"
          search={false}
          className="ml-auto max-w-[320px] flex-[1_1_220px]"
          end={
            find.trim() ? (
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label="Clear search"
                onClick={() => setFind("")}
              >
                <Icon name="x" size="xs" />
              </Button>
            ) : undefined
          }
        />
      </div>

      {scope === "template" && templateCategories.length > 0 && (
        <Tabs
          label="Workflow roles"
          look="keys"
          fold={false}
          tabs={[
            { key: "all", label: "All roles" },
            ...templateCategories.map((cat) => ({
              key: cat,
              label: cat,
              count: templateAll.filter((s) => s.category === cat).length,
            })),
          ]}
          current={category}
          onPick={setCategory}
        />
      )}

      {sections.length > 0 ? (
        <div className="flex flex-col gap-7">
          {sections.map((section) => {
            const isSearching = find.trim() !== "";
            const isExpanded = Boolean(expanded[section.key]) || isSearching;
            const shown = isExpanded ? section.items : section.items.slice(0, INITIAL_GROUP_LIMIT);
            const remaining = section.items.length - shown.length;
            return (
              <section
                key={section.key}
                aria-label={section.title}
                className="flex flex-col gap-2.5"
              >
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <h2 className="m-0 text-row font-medium">
                    {section.title}{" "}
                    <span className="font-normal text-ink-3 tabular-nums">
                      {section.items.length}
                    </span>
                  </h2>
                  <span className="text-faint text-ink-3">{section.note}</span>
                </div>
                <div className={CATALOG_GRID}>
                  {shown.map((skill) => (
                    <SkillCard
                      key={skill.id}
                      skill={skill}
                      onInspect={() => setInspectingId(skill.id)}
                    />
                  ))}
                </div>
                {remaining > 0 && (
                  <div className="pt-1">
                    <Button
                      variant="quiet"
                      size="sm"
                      onClick={() => setExpanded((prev) => ({ ...prev, [section.key]: true }))}
                    >
                      Show {remaining} more in {section.title}
                    </Button>
                  </div>
                )}
              </section>
            );
          })}
        </div>
      ) : (
        <Empty
          inline
          title={
            find.trim()
              ? `No skill matches "${find.trim()}".`
              : scope === "personal"
                ? "No personal skills yet. Import or create one above."
                : "No skills in this group yet."
          }
        />
      )}

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-paper bg-paper px-4 py-3 text-meta text-ink-2 shadow-line">
        <span>
          App-specific skills load automatically when you connect an app and can be managed per
          connector.
        </span>
        <div className="flex items-center gap-3">
          <Button variant="link" onClick={onOpenTeammates}>
            View Teammates
          </Button>
          <Button variant="link" onClick={onOpenConnectors}>
            View Connectors
          </Button>
        </div>
      </div>

      {inspecting && (
        <SkillInspectDrawer skill={inspecting} onClose={() => setInspectingId(null)} />
      )}
    </div>
  );
}

function SkillCard({ skill, onInspect }: { skill: SkillView; onInspect: () => void }) {
  const actions = useSkillActions();
  const offline = useOffline();
  const [saving, setSaving] = useState(false);

  const flip = async () => {
    setSaving(true);
    const done = await attempt(actions.setEnabled(skill.id, !skill.enabled));
    if (!done.ok) toast(failureWords(done.error, "Atlas could not save that. Nothing changed."));
    setSaving(false);
  };

  const title = displayTitle(skill.name);
  const badge = skill.category ?? (skillKindOf(skill) === "personal" ? "Personal" : "Built-in");

  return (
    <article
      aria-label={title}
      tabIndex={0}
      data-app-tile=""
      {...actsOnReturn}
      onKeyDown={(event) => {
        if (event.key !== "Enter" || event.target !== event.currentTarget) return;
        event.preventDefault();
        onInspect();
      }}
      onClick={(event) => {
        if (event.target instanceof Element && event.target.closest("button")) return;
        onInspect();
      }}
      className="flex min-w-0 cursor-pointer flex-col gap-2.5 rounded-paper bg-paper-2 p-3.5 shadow-edge transition-colors duration-150 ease-paper hover:bg-paper motion-reduce:transition-none"
    >
      <div className="flex min-w-0 items-center gap-2.5">
        <span
          aria-hidden="true"
          className="grid size-9 flex-none place-items-center rounded-inset bg-paper text-faint font-medium text-ink-2"
        >
          {skillInitials(skill.name)}
        </span>
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <b className="truncate text-body font-medium text-ink">{title}</b>
          <code className="truncate font-mono text-faint text-ink-3">/{skill.name}</code>
        </span>
        <Switch
          on={skill.enabled}
          label={title}
          disabled={offline || saving}
          onFlip={() => void flip()}
        />
      </div>
      {skill.description && (
        <p className="m-0 line-clamp-2 text-faint leading-[1.45] text-ink-3">{skill.description}</p>
      )}
      <div className="mt-auto flex items-center justify-between pt-0.5 text-faint text-ink-3">
        <span className="chip">
          <span
            aria-hidden="true"
            className={
              skill.enabled ? "size-1.5 rounded-full bg-ink" : "size-1.5 rounded-full bg-ink-4"
            }
          />
          {badge}
        </span>
        <span>Inspect</span>
      </div>
    </article>
  );
}

function SkillInspectDrawer({ skill, onClose }: { skill: SkillView; onClose: () => void }) {
  const read = useSkillRead(skill.id);
  const actions = useSkillActions();
  const offline = useOffline();
  const [saving, setSaving] = useState(false);
  const [removing, setRemoving] = useState(false);

  const flip = async () => {
    setSaving(true);
    const done = await attempt(actions.setEnabled(skill.id, !skill.enabled));
    if (!done.ok) toast(failureWords(done.error, "Atlas could not save that. Nothing changed."));
    setSaving(false);
  };

  const remove = async () => {
    setRemoving(true);
    const done = await attempt(actions.removeSkill(skill.id));
    setRemoving(false);
    if (!done.ok) {
      toast(failureWords(done.error, "Atlas could not remove that skill."));
      return;
    }
    toast(`${displayTitle(skill.name)} was removed.`);
    onClose();
  };

  const kind = skillKindOf(skill);
  const title = displayTitle(skill.name);
  const sourceLabel =
    kind === "personal" ? "Personal" : kind === "template" ? "Role workflow" : "Built-in";

  return (
    <Drawer
      title={title}
      mark={
        <span
          aria-hidden="true"
          className="grid size-9 flex-none place-items-center rounded-inset bg-paper text-faint font-medium text-ink-2"
        >
          {skillInitials(skill.name)}
        </span>
      }
      sub={<code className="font-mono text-faint text-ink-3">/{skill.name}</code>}
      onClose={onClose}
      foot={
        <>
          {kind === "personal" && (
            <Button variant="sever" disabled={offline || removing} onClick={() => void remove()}>
              {removing ? "Removing" : "Remove skill"}
            </Button>
          )}
          <Button variant="primary" className="ml-auto" onClick={onClose}>
            Done
          </Button>
        </>
      }
    >
      <div className="flex items-center justify-between gap-3 rounded-paper bg-paper px-4 py-3 shadow-line">
        <span className="text-body font-medium text-ink">
          {skill.enabled ? "Active for Atlas" : "Off"}
        </span>
        <Switch
          on={skill.enabled}
          label={`Enable ${title}`}
          disabled={offline || saving}
          onFlip={() => void flip()}
        />
      </div>

      {skill.description && <p className="m-0 text-body text-ink-2">{skill.description}</p>}

      <FactRows
        rows={[
          [
            "spark",
            "Command",
            <code key="cmd" className="font-mono">
              /{skill.name}
            </code>,
          ],
          ["book", "Source", sourceLabel],
          ...(skill.category ? ([["layers", "Category", skill.category]] as const) : []),
          ...(read.data?.files.length
            ? ([["file", "Files", read.data.files.join(", ")]] as const)
            : []),
        ]}
      />

      <PanelGroup label="Instructions (SKILL.md)">
        <div className="rounded-paper bg-paper p-3.5 text-meta text-ink-2 shadow-line">
          {read.isPending ? (
            <p className="m-0 text-faint text-ink-3">Loading instructions...</p>
          ) : read.isError || !read.data ? (
            <p className="m-0 text-faint text-ink-3">Could not load this skill.</p>
          ) : (
            <Markdown text={stripSkillFrontmatter(read.data.content)} />
          )}
        </div>
      </PanelGroup>
    </Drawer>
  );
}

function stripSkillFrontmatter(raw: string): string {
  return raw.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n*/, "").trim() || raw;
}

function encodeUtf8Base64(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary);
}

function slugOf(value: string): string {
  return value
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 80);
}

export function NewSkillDrawer({ onClose }: { onClose: () => void }) {
  const actions = useSkillActions();
  const offline = useOffline();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [instructions, setInstructions] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const slug = slugOf(name);
    if (!slug) {
      setError("Give this skill a name with letters or numbers.");
      return;
    }
    const cleanDesc = description.trim();
    if (!cleanDesc) {
      setError("Add a short description so Atlas knows when to use this skill.");
      return;
    }
    const body = instructions.trim() || `# ${name.trim()}\n`;
    const skillMd = `---\nname: ${slug}\ndescription: ${JSON.stringify(cleanDesc)}\n---\n\n${body}\n`;
    setError(null);
    setSaving(true);
    const done = await attempt(actions.importSkill({ "SKILL.md": encodeUtf8Base64(skillMd) }));
    setSaving(false);
    if (!done.ok) {
      const msg = failureWords(done.error, "Atlas could not save that skill.");
      setError(msg);
      return;
    }
    toast(`${name.trim()} saved to Your skills.`);
    onClose();
  };

  return (
    <Drawer
      title="New skill"
      sub={<span className="text-faint text-ink-3">Saved to Your skills as SKILL.md</span>}
      onClose={onClose}
      foot={
        <>
          <Button variant="quiet" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
            className="ml-auto"
            disabled={offline || saving}
            onClick={(event) => void submit(event)}
          >
            {saving ? "Saving" : "Save skill"}
          </Button>
        </>
      }
    >
      <form onSubmit={(event) => void submit(event)} className="flex flex-col gap-4">
        <DrawerField
          alone
          label="Name"
          placeholder="Weekly board brief"
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
        <DrawerField
          alone
          label="When to use it"
          placeholder="Compile ARR movement, risks, and customer wins every Monday."
          value={description}
          onChange={(event) => setDescription(event.target.value)}
        />
        <DrawerText
          label="Instructions"
          placeholder="1. Pull closed-won deals from the past 7 days..."
          value={instructions}
          onChange={(event) => setInstructions(event.target.value)}
        />
        {error && (
          <p role="alert" className="m-0 text-meta text-ink">
            {error}
          </p>
        )}
      </form>
    </Drawer>
  );
}
