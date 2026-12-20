// Teammates tab inside Plugins: active roster and specialist templates to add in one click.
import { useState } from "react";
import type { TeammateView } from "../../../contract/generated";
import { failureWords } from "../../api";
import { useCreateTeammate, useDeleteTeammate, useTeammates } from "../../api/teammates";
import { Drawer } from "../../components/drawer";
import { actsOnReturn } from "../../components/fresh-press-guard";
import { Icon } from "../../components/icon";
import { Empty, ReadFailed, Skeleton, Tabs } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { SearchField } from "../../components/ui/search-field";
import { attempt } from "../../lib/attempt";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import { CATALOG_GRID, FactRows, PANEL_BOX, PanelGroup } from "../connectors";
import { TeammateAvatar } from "../teammates/TeammateAvatar";
import {
  TEAMMATE_ROLES,
  TEAMMATE_TEMPLATES,
  type TeammateRole,
  type TeammateTemplate,
  templateInstructionText,
} from "./teammate-templates";

type RoleFilter = "all" | TeammateRole;

function matchesTemplate(template: TeammateTemplate, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return (
    template.name.toLowerCase().includes(q) ||
    template.role.toLowerCase().includes(q) ||
    template.summary.toLowerCase().includes(q) ||
    template.skills.some((skill) => skill.toLowerCase().includes(q))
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
  template: TeammateTemplate,
  members: readonly TeammateView[],
): TeammateView | undefined {
  const target = template.name.toLowerCase();
  return members.find((m) => m.name.trim().toLowerCase() === target);
}

export function TeammatesTab() {
  const navigator = useNavigator();
  const offline = useOffline();
  const read = useTeammates({ includeHidden: false });
  const create = useCreateTeammate();
  const remove = useDeleteTeammate();
  const [role, setRole] = useState<RoleFilter>("all");
  const [find, setFind] = useState("");
  const [addingId, setAddingId] = useState<string | null>(null);
  const [removingId, setRemovingId] = useState<string | null>(null);
  const [preview, setPreview] = useState<
    | { kind: "template"; template: TeammateTemplate }
    | { kind: "member"; member: TeammateView }
    | null
  >(null);

  const members = read.data ?? [];
  const visibleMembers = members.filter((member) => matchesMember(member, find));
  const availableTemplates = TEAMMATE_TEMPLATES.filter((template) => {
    if (findMatchingMember(template, members)) return false;
    if (role !== "all" && template.role !== role) return false;
    return matchesTemplate(template, find);
  });

  const addTemplate = async (template: TeammateTemplate) => {
    setAddingId(template.id);
    const done = await attempt(
      create.mutateAsync({
        name: template.name,
        label: template.role,
        description: templateInstructionText(template),
        avatar_color: template.avatarColor,
        avatar_shape: template.avatarShape,
        kickstart: true,
      }),
    );
    setAddingId(null);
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

  if (read.isPending && !read.data) {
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

  const roleTabs = [
    { key: "all" as const, label: "All roles" },
    ...TEAMMATE_ROLES.map((item) => ({
      key: item,
      label: item,
      count: TEAMMATE_TEMPLATES.filter((t) => t.role === item && !findMatchingMember(t, members))
        .length,
    })).filter((tab) => tab.count > 0),
  ];

  return (
    <div className="@container flex flex-col gap-7">
      {visibleMembers.length > 0 && (
        <section aria-label="On your team" className="flex flex-col gap-2.5">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="m-0 text-row font-medium">
              On your team{" "}
              <span className="font-normal text-ink-3 tabular-nums">{visibleMembers.length}</span>
            </h2>
            <span className="text-faint text-ink-3">
              Pinned in your sidebar Team list with their own chat, memory, and routines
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
          <h2 className="m-0 text-row font-medium">
            Add a specialist teammate{" "}
            <span className="font-normal text-ink-3 tabular-nums">{availableTemplates.length}</span>
          </h2>
          <SearchField
            value={find}
            onValue={setFind}
            placeholder="Find a teammate or role"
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
          label="Teammate roles"
          look="keys"
          fold={false}
          tabs={roleTabs}
          current={role}
          onPick={setRole}
        />

        {availableTemplates.length > 0 ? (
          <div className={CATALOG_GRID}>
            {availableTemplates.map((template) => (
              <TemplateCard
                key={template.id}
                template={template}
                busy={addingId === template.id}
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
                : "Every specialist template in this role is already on your team."
            }
          />
        )}
      </section>

      {preview?.kind === "template" && (
        <TemplateDrawer
          template={preview.template}
          busy={addingId === preview.template.id}
          offline={offline}
          onAdd={() => void addTemplate(preview.template)}
          onClose={() => setPreview(null)}
        />
      )}

      {preview?.kind === "member" && (
        <MemberDrawer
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
        <TeammateAvatar
          name={member.name}
          color={member.avatar_color}
          shape={member.avatar_shape}
          size="lg"
          working={member.working}
        />
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <b className="truncate text-body font-medium text-ink">{member.name}</b>
          <span className="truncate text-faint text-ink-3">
            {member.label || (member.is_primary ? "Primary" : "Teammate")}
            {(member.routine_count ?? 0) > 0 ? ` · ${member.routine_count ?? 0} routines` : ""}
          </span>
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
  template: TeammateTemplate;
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
        <TeammateAvatar
          name={template.name}
          color={template.avatarColor}
          shape={template.avatarShape}
          size="lg"
        />
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <b className="truncate text-body font-medium text-ink">{template.name}</b>
          <span className="truncate text-faint text-ink-3">
            {template.role} · {template.skills.length} skills
          </span>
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
      <p className="m-0 line-clamp-2 text-faint leading-[1.45] text-ink-3">{template.summary}</p>
      <div className="mt-auto flex items-center justify-between pt-0.5 text-faint text-ink-3">
        <span className="chip">{template.role}</span>
        <span>Preview skills</span>
      </div>
    </article>
  );
}

function TemplateDrawer({
  template,
  busy,
  offline,
  onAdd,
  onClose,
}: {
  template: TeammateTemplate;
  busy: boolean;
  offline: boolean;
  onAdd: () => void;
  onClose: () => void;
}) {
  return (
    <Drawer
      title={template.name}
      mark={
        <TeammateAvatar
          name={template.name}
          color={template.avatarColor}
          shape={template.avatarShape}
          size="lg"
        />
      }
      sub={<span className="text-faint text-ink-3">{template.role} specialist</span>}
      onClose={onClose}
      foot={
        <>
          <span className="text-faint text-ink-3">Adds to your sidebar Team list</span>
          <Button variant="primary" className="ml-auto" disabled={offline || busy} onClick={onAdd}>
            <Icon name="plus" size="xs" />
            {busy ? "Adding" : "Add to team"}
          </Button>
        </>
      }
    >
      <p className="m-0 text-body text-ink-2">{template.summary}</p>
      <FactRows
        rows={[
          ["people", "Role", template.role],
          ["book", "Bundled skills", `${template.skills.length} workflow skills`],
        ]}
      />
      <PanelGroup label="Standing instructions">
        <div className="rounded-paper bg-paper p-3.5 text-meta leading-relaxed text-ink-2 shadow-line">
          {template.instructions}
        </div>
      </PanelGroup>
      <PanelGroup label={`Bundled skills (${template.skills.length})`}>
        <ul aria-label="Bundled skills" className={PANEL_BOX}>
          {template.skills.map((skill) => (
            <li key={skill} className="flex items-center justify-between gap-3 px-4 py-2.5">
              <span className="truncate text-meta font-medium text-ink">
                {skill.replaceAll("-", " ")}
              </span>
              <code className="flex-none font-mono text-faint text-ink-3">/{skill}</code>
            </li>
          ))}
        </ul>
      </PanelGroup>
    </Drawer>
  );
}

function MemberDrawer({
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
  return (
    <Drawer
      title={member.name}
      mark={
        <TeammateAvatar
          name={member.name}
          color={member.avatar_color}
          shape={member.avatar_shape}
          size="lg"
          working={member.working}
        />
      }
      sub={
        <span className="text-faint text-ink-3">
          {member.label || (member.is_primary ? "Primary teammate" : "Teammate")}
        </span>
      }
      onClose={onClose}
      foot={
        <>
          {!member.is_primary && (
            <Button variant="sever" disabled={offline || busy} onClick={onRemove}>
              {busy ? "Removing" : "Remove from team"}
            </Button>
          )}
          <Button variant="primary" className="ml-auto" onClick={onOpenChat}>
            Open chat
          </Button>
        </>
      }
    >
      <FactRows
        rows={[
          ["people", "Role", member.label || (member.is_primary ? "Primary" : "Custom")],
          ["book", "Memories", String(member.memory_count ?? 0)],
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
    </Drawer>
  );
}
