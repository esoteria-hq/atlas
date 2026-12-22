// Teammates tab inside Plugins: active roster and the full Grok Bot marketplace catalog.
import { useState } from "react";
import type {
  TeammateTemplatePluginView,
  TeammateTemplateSummaryView,
  TeammateView,
} from "../../../contract/generated";
import { failureWords } from "../../api";
import {
  useCreateTeammateFromTemplate,
  useDeleteTeammate,
  useTeammateSkills,
  useTeammateTemplate,
  useTeammateTemplates,
  useTeammates,
} from "../../api/teammates";
import { Modal } from "../../components/modal";
import { actsOnReturn } from "../../components/fresh-press-guard";
import { Icon } from "../../components/icon";
import { Empty, ReadFailed, Skeleton, Tabs, SectionLabel } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { SearchField } from "../../components/ui/search-field";
import { attempt } from "../../lib/attempt";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import { CATALOG_GRID, FactRows, PANEL_BOX, PanelGroup } from "../connectors";
import { TeammateAvatar } from "../teammates/TeammateAvatar";

function matchesTemplate(template: TeammateTemplateSummaryView, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return (
    template.name.toLowerCase().includes(q) ||
    template.title.toLowerCase().includes(q) ||
    template.slug.toLowerCase().includes(q) ||
    template.description.toLowerCase().includes(q) ||
    template.creator_name.toLowerCase().includes(q) ||
    template.categories.some((category) => category.toLowerCase().includes(q)) ||
    template.plugins.some((plugin) => plugin.name.toLowerCase().includes(q))
  );
}

function matchesMember(member: TeammateView, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return (
    member.name.toLowerCase().includes(q) ||
    member.label.toLowerCase().includes(q) ||
    member.description.toLowerCase().includes(q)
  );
}

function findMatchingMember(
  template: TeammateTemplateSummaryView,
  members: readonly TeammateView[],
): TeammateView | undefined {
  const bySlug = members.find((m) => m.template_slug === template.slug);
  if (bySlug) return bySlug;
  const target = template.name.trim().toLowerCase();
  return members.find((m) => m.name.trim().toLowerCase() === target);
}

/** The catalog's one category that names a publisher (`atlas/marketplace_templates`). */
export const PUBLISHER = "From Grok Bot Team";
const GENERAL = "General";

function primaryCategory(template: TeammateTemplateSummaryView): string {
  for (const cat of template.categories) {
    if (cat !== PUBLISHER) return cat;
  }
  return GENERAL;
}

function pluginStatusLabel(status: TeammateTemplatePluginView["status"]): string {
  switch (status) {
    case "connected":
      return "Connected";
    case "needs_reconnect":
      return "Needs sign-in";
    case "available":
      return "Not connected";
    case "unavailable":
      return "Not available in Atlas yet";
  }
}

/** A card has room for two counts; the template's panel gives its memories too. */
function countsLine(template: TeammateTemplateSummaryView): string {
  const parts: string[] = [];
  if (template.skill_count > 0) {
    parts.push(`${template.skill_count} ${template.skill_count === 1 ? "skill" : "skills"}`);
  }
  if (template.routine_count > 0) {
    parts.push(
      `${template.routine_count} ${template.routine_count === 1 ? "routine" : "routines"}`,
    );
  }
  return parts.join(" · ") || primaryCategory(template);
}

export function TeammatesTab() {
  const navigator = useNavigator();
  const offline = useOffline();
  const read = useTeammates({ includeHidden: false });
  const catalog = useTeammateTemplates();
  const createFromTemplate = useCreateTeammateFromTemplate();
  const remove = useDeleteTeammate();
  const [category, setCategory] = useState("all");
  const [find, setFind] = useState("");
  const [addingSlug, setAddingSlug] = useState<string | null>(null);
  const [removingId, setRemovingId] = useState<string | null>(null);
  const [preview, setPreview] = useState<
    | { kind: "template"; template: TeammateTemplateSummaryView }
    | { kind: "member"; member: TeammateView }
    | null
  >(null);

  const members = read.data ?? [];
  // Who has a line of work comes first; the ones for anything at all come after.
  const templates = [...(catalog.data?.templates ?? [])].sort(
    (a, b) => Number(primaryCategory(a) === GENERAL) - Number(primaryCategory(b) === GENERAL),
  );
  // Who first published a template is its credit line, not a kind of work to browse by.
  const categories = (catalog.data?.categories ?? []).filter((one) => one !== PUBLISHER);
  const visibleMembers = members.filter((member) => matchesMember(member, find));
  const availableTemplates = templates.filter((template) => {
    if (findMatchingMember(template, members)) return false;
    if (category !== "all" && !template.categories.includes(category)) return false;
    return matchesTemplate(template, find);
  });

  const addTemplate = async (template: TeammateTemplateSummaryView) => {
    setAddingSlug(template.slug);
    const done = await attempt(
      createFromTemplate.mutateAsync({
        slug: template.slug,
        kickstart: true,
      }),
    );
    setAddingSlug(null);
    if (!done.ok) {
      toast(failureWords(done.error, "Atlas could not add that teammate right now."));
      return;
    }
    toast(`${template.name} joined your team.`);
    setPreview(null);
  };

  const removeMember = async (member: TeammateView) => {
    setRemovingId(member.id);
    const done = await attempt(remove.mutateAsync(member.id));
    setRemovingId(null);
    if (!done.ok) {
      toast(failureWords(done.error, "Atlas could not remove that teammate right now."));
      return;
    }
    toast(`${member.name} was removed from your team.`);
    setPreview(null);
  };

  if ((read.isPending && !read.data) || (catalog.isPending && !catalog.data)) {
    return <Skeleton rows={6} height={56} columns={3} />;
  }
  if (read.isError && !read.data) {
    return (
      <ReadFailed
        what="your teammates"
        busy={read.isFetching}
        onRetry={() => void read.refetch()}
      />
    );
  }
  if (catalog.isError && !catalog.data) {
    return (
      <ReadFailed
        what="teammate templates"
        busy={catalog.isFetching}
        onRetry={() => void catalog.refetch()}
      />
    );
  }

  const categoryTabs = [
    { key: "all", label: "All categories" },
    ...categories
      .map((item) => ({
        key: item,
        label: item,
        count: templates.filter(
          (t) => t.categories.includes(item) && !findMatchingMember(t, members),
        ).length,
      }))
      .filter((tab) => tab.count > 0),
  ];

  return (
    <div className="@container flex flex-col gap-7">
      {visibleMembers.length > 0 && (
        <section aria-label="On your team" className="flex flex-col gap-2.5">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <SectionLabel count={visibleMembers.length}>On your team</SectionLabel>
            <span className="text-faint text-ink-3">
              Pinned in your sidebar Team list with their own chat, memory, skills, and routines
            </span>
          </div>
          <div className={CATALOG_GRID}>
            {visibleMembers.map((member) => (
              <ActiveTeammateCard
                key={member.id}
                member={member}
                onOpenChat={() => navigator.go("session", { id: member.session_id })}
                onInspect={() => setPreview({ kind: "member", member })}
              />
            ))}
          </div>
        </section>
      )}

      <section aria-label="Add a specialist teammate" className="flex flex-col gap-3.5">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <SectionLabel count={availableTemplates.length}>Add a specialist teammate</SectionLabel>
          <SearchField
            value={find}
            onValue={setFind}
            placeholder="Find a teammate, category, or app"
            label="Search teammates"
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

        <Tabs
          label="Teammate categories"
          fold={false}
          tabs={categoryTabs}
          current={category}
          onPick={setCategory}
        />

        {availableTemplates.length > 0 ? (
          <div className={CATALOG_GRID}>
            {availableTemplates.map((template) => (
              <TemplateCard
                key={template.slug}
                template={template}
                busy={addingSlug === template.slug}
                offline={offline}
                onAdd={() => void addTemplate(template)}
                onInspect={() => setPreview({ kind: "template", template })}
              />
            ))}
          </div>
        ) : (
          <Empty
            inline
            title={
              find.trim()
                ? `No teammate matches "${find.trim()}".`
                : "Every specialist template in this category is already on your team."
            }
          />
        )}
      </section>

      {preview?.kind === "template" && (
        <TemplateModal
          template={preview.template}
          busy={addingSlug === preview.template.slug}
          offline={offline}
          onAdd={() => void addTemplate(preview.template)}
          onClose={() => setPreview(null)}
        />
      )}

      {preview?.kind === "member" && (
        <MemberModal
          member={preview.member}
          busy={removingId === preview.member.id}
          offline={offline}
          onOpenChat={() => {
            const sessionId = preview.member.session_id;
            setPreview(null);
            navigator.go("session", { id: sessionId });
          }}
          onRemove={() => void removeMember(preview.member)}
          onClose={() => setPreview(null)}
        />
      )}
    </div>
  );
}

function ActiveTeammateCard({
  member,
  onOpenChat,
  onInspect,
}: {
  member: TeammateView;
  onOpenChat: () => void;
  onInspect: () => void;
}) {
  const role = member.label || (member.is_primary ? "Primary" : "Teammate");
  const statsBits: string[] = role === member.name ? [] : [role];
  if ((member.skill_count ?? 0) > 0) statsBits.push(`${member.skill_count} skills`);
  if ((member.routine_count ?? 0) > 0) statsBits.push(`${member.routine_count} routines`);

  return (
    <article
      aria-label={member.name}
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
        <TeammateAvatar color={member.avatar_color} size="lg" working={member.working} />
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <b className="truncate text-body font-medium text-ink">{member.name}</b>
          <span className="truncate text-faint text-ink-3">{statsBits.join(" · ")}</span>
        </span>
        <Button size="sm" variant="quiet" className="flex-none" onClick={onOpenChat}>
          Open chat
        </Button>
      </div>
      {member.description && (
        <p className="m-0 line-clamp-2 text-faint leading-[1.45] text-ink-3">
          {member.description}
        </p>
      )}
      <div className="mt-auto flex items-center justify-between pt-0.5 text-faint text-ink-3">
        <span className="chip">
          <span aria-hidden="true" className="size-1.5 rounded-full bg-ink" />
          On team
        </span>
        <span>Inspect</span>
      </div>
    </article>
  );
}

function TemplateCard({
  template,
  busy,
  offline,
  onAdd,
  onInspect,
}: {
  template: TeammateTemplateSummaryView;
  busy: boolean;
  offline: boolean;
  onAdd: () => void;
  onInspect: () => void;
}) {
  return (
    <article
      aria-label={template.name}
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
      className="flex min-w-0 cursor-pointer flex-col gap-2.5 rounded-paper bg-paper-2 p-3.5 shadow-line transition-colors duration-150 ease-paper hover:bg-paper motion-reduce:transition-none"
    >
      <div className="flex min-w-0 items-center gap-2.5">
        <TeammateAvatar color={template.avatar_color} size="lg" />
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <b className="truncate text-body font-medium text-ink">{template.name}</b>
          <span className="truncate text-faint text-ink-3">{countsLine(template)}</span>
        </span>
        <Button
          size="sm"
          variant="quiet"
          className="flex-none"
          disabled={offline || busy}
          aria-label={`Add ${template.name} to team`}
          onClick={onAdd}
        >
          <Icon name="plus" size="xs" />
          {busy ? "Adding" : "Add"}
        </Button>
      </div>
      <p className="m-0 line-clamp-2 text-faint leading-[1.45] text-ink-3">
        {template.description}
      </p>
      <div className="mt-auto flex items-center justify-between gap-2 pt-0.5 text-faint text-ink-3">
        <span className="chip truncate">{primaryCategory(template)}</span>
        <span className="truncate">
          {template.creator_name ? `by ${template.creator_name}` : "Preview"}
        </span>
      </div>
    </article>
  );
}

function TemplateModal({
  template,
  busy,
  offline,
  onAdd,
  onClose,
}: {
  template: TeammateTemplateSummaryView;
  busy: boolean;
  offline: boolean;
  onAdd: () => void;
  onClose: () => void;
}) {
  const detailQuery = useTeammateTemplate(template.slug);
  const detail = detailQuery.data;

  return (
    <Modal
      title={template.name}
      mark={<TeammateAvatar color={template.avatar_color} size="lg" />}
      sub={
        <span className="text-faint text-ink-3">
          {primaryCategory(template)}
          {template.creator_name ? ` · by ${template.creator_name}` : ""}
        </span>
      }
      onClose={onClose}
      foot={
        <>
          <span className="text-faint text-ink-3">
            Saves memories, skills, and paused routines, then starts setup chat
          </span>
          <Button variant="primary" disabled={offline || busy} onClick={onAdd}>
            <Icon name="plus" size="xs" />
            {busy ? "Adding" : "Add to team"}
          </Button>
        </>
      }
    >
      <p className="m-0 text-body text-ink-2">{template.description}</p>
      <FactRows
        rows={[
          ["people", "Categories", template.categories.join(", ") || primaryCategory(template)],
          [
            "book",
            "Included",
            `${template.memory_count} memories · ${template.skill_count} skills · ${template.routine_count} routines`,
          ],
          ...(template.getting_started_skill
            ? ([["spark", "First chat skill", template.getting_started_skill]] as const)
            : []),
        ]}
      />

      {template.plugins.length > 0 && (
        <PanelGroup label={`Apps · ${template.plugins.length}`}>
          <ul aria-label="Template apps" className={PANEL_BOX}>
            {template.plugins.map((plugin) => (
              <li
                key={`${plugin.plugin_id}-${plugin.name}`}
                className="flex flex-col gap-0.5 px-4 py-2.5"
              >
                <div className="flex items-center justify-between gap-3">
                  <span className="truncate text-meta font-medium text-ink">{plugin.name}</span>
                  <span className="flex-none text-faint text-ink-3">
                    {pluginStatusLabel(plugin.status)}
                  </span>
                </div>
                {plugin.description && (
                  <p className="m-0 text-faint text-ink-3">{plugin.description}</p>
                )}
              </li>
            ))}
          </ul>
        </PanelGroup>
      )}

      {detailQuery.isPending && !detail ? (
        <Skeleton rows={4} height={56} columns={1} />
      ) : (
        <>
          {detail && detail.memories.length > 0 && (
            <PanelGroup label={`Memories · ${detail.memories.length}`}>
              <ul aria-label="Template memories" className={PANEL_BOX}>
                {detail.memories.map((memory, idx) => (
                  <li key={idx} className="flex flex-col gap-1 px-4 py-2.5">
                    <span className="text-faint text-ink-3">
                      {memory.kind === "profile" ? "Profile instruction" : "Journal"}
                    </span>
                    <p className="m-0 text-meta leading-relaxed whitespace-pre-wrap text-ink-2">
                      {memory.content}
                    </p>
                  </li>
                ))}
              </ul>
            </PanelGroup>
          )}

          {detail && detail.skills.length > 0 && (
            <PanelGroup label={`Skills · ${detail.skills.length}`}>
              <ul aria-label="Template skills" className={PANEL_BOX}>
                {detail.skills.map((skill) => (
                  <li key={skill.slug} className="px-4 py-2.5">
                    <details>
                      <summary className="flex cursor-pointer items-center justify-between gap-3 text-meta font-medium text-ink">
                        <span className="truncate">{skill.name}</span>
                        <code className="flex-none font-mono text-faint text-ink-3">
                          /{skill.slug}
                        </code>
                      </summary>
                      {skill.description && (
                        <p className="mt-1.5 mb-0 text-faint text-ink-3">{skill.description}</p>
                      )}
                      <pre className="mt-2 mb-0 max-h-60 overflow-auto rounded-paper bg-paper-2 p-2.5 font-mono text-faint leading-relaxed whitespace-pre-wrap text-ink-2">
                        {skill.content}
                      </pre>
                    </details>
                  </li>
                ))}
              </ul>
            </PanelGroup>
          )}

          {detail && detail.routines.length > 0 && (
            <PanelGroup label={`Routines (${detail.routines.length}, start paused)`}>
              <ul aria-label="Template routines" className={PANEL_BOX}>
                {detail.routines.map((routine) => (
                  <li key={routine.slug || routine.name} className="px-4 py-2.5">
                    <details>
                      <summary className="cursor-pointer text-meta font-medium text-ink">
                        {routine.name}
                      </summary>
                      {routine.description && (
                        <p className="mt-1.5 mb-0 text-faint text-ink-3">{routine.description}</p>
                      )}
                      <pre className="mt-2 mb-0 max-h-60 overflow-auto rounded-paper bg-paper-2 p-2.5 font-mono text-faint leading-relaxed whitespace-pre-wrap text-ink-2">
                        {routine.content}
                      </pre>
                    </details>
                  </li>
                ))}
              </ul>
            </PanelGroup>
          )}
        </>
      )}
    </Modal>
  );
}

function MemberModal({
  member,
  busy,
  offline,
  onOpenChat,
  onRemove,
  onClose,
}: {
  member: TeammateView;
  busy: boolean;
  offline: boolean;
  onOpenChat: () => void;
  onRemove: () => void;
  onClose: () => void;
}) {
  const skillsQuery = useTeammateSkills(member.id);
  const savedSkills = skillsQuery.data ?? [];

  return (
    <Modal
      title={member.name}
      mark={<TeammateAvatar color={member.avatar_color} size="lg" working={member.working} />}
      sub={
        <span className="text-faint text-ink-3">
          {member.label || (member.is_primary ? "Primary teammate" : "Teammate")}
        </span>
      }
      onClose={onClose}
      foot={
        <>
          {!member.is_primary && (
            <Button
              variant="sever"
              className="mr-auto"
              disabled={offline || busy}
              onClick={onRemove}
            >
              {busy ? "Removing" : "Remove from team"}
            </Button>
          )}
          <Button variant="primary" onClick={onOpenChat}>
            Open chat
          </Button>
        </>
      }
    >
      <FactRows
        rows={[
          ["people", "Role", member.label || (member.is_primary ? "Primary" : "Custom")],
          ["book", "Memories", String(member.memory_count ?? 0)],
          ["spark", "Skills", String(member.skill_count ?? savedSkills.length)],
          ["repeat", "Routines", String(member.routine_count ?? 0)],
        ]}
      />
      {member.description && (
        <PanelGroup label="Standing instructions">
          <div className="rounded-paper bg-paper p-3.5 text-meta leading-relaxed whitespace-pre-wrap text-ink-2 shadow-line">
            {member.description}
          </div>
        </PanelGroup>
      )}
      {savedSkills.length > 0 && (
        <PanelGroup label={`Saved skills · ${savedSkills.length}`}>
          <ul aria-label="Saved teammate skills" className={PANEL_BOX}>
            {savedSkills.map((skill) => (
              <li key={skill.slug} className="flex items-center justify-between gap-3 px-4 py-2.5">
                <span className="truncate text-meta font-medium text-ink">{skill.name}</span>
                <code className="flex-none font-mono text-faint text-ink-3">/{skill.slug}</code>
              </li>
            ))}
          </ul>
        </PanelGroup>
      )}
    </Modal>
  );
}
