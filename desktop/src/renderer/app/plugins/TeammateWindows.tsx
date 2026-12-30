// The windows behind a card on Teammates: someone to add, and someone on the team.
import type { ReactNode } from "react";
import type {
  TeammateTemplatePluginView,
  TeammateTemplateSummaryView,
  TeammateView,
} from "../../../contract/generated";
import { useTeammateSkills, useTeammateTemplate } from "../../api/teammates";
import { Modal } from "../../components/modal";
import { Icon } from "../../components/icon";
import { Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { ConnectorMark, FactRows, PANEL_BOX, PanelGroup } from "../connectors";
import { TeammatePortrait, underTheHand } from "../teammates/TeammatePortrait";
import { markIdOf, primaryCategory } from "./teammate-templates";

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

export function TemplateModal({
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
      size="lg"
      title={template.name}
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
      <Beside
        about={
          <>
            <TeammatePortrait
              name={template.name}
              color={template.avatar_color}
              joining={busy}
              className="mx-auto size-40"
            />
            <p className="m-0 text-body text-ink-2">{template.description}</p>
          </>
        }
      >
        <FactRows
          rows={[
            ["people", "Categories", template.categories.join(", ") || primaryCategory(template)],
            [
              "book",
              "Included",
              `${template.memory_count} memories · ${template.skill_count} skills · ${template.routine_count} routines`,
            ],
            ...(template.getting_started_skill
              ? ([["bolt", "First chat skill", template.getting_started_skill]] as const)
              : []),
          ]}
        />

        {template.plugins.length > 0 && (
          <PanelGroup label={`Apps · ${template.plugins.length}`}>
            <ul aria-label="Template apps" className={PANEL_BOX}>
              {template.plugins.map((plugin) => (
                <li
                  key={`${plugin.plugin_id}-${plugin.name}`}
                  className="flex items-center gap-3.5 px-4 py-2.5"
                >
                  <ConnectorMark
                    c={{ id: markIdOf(plugin) ?? plugin.plugin_id, monogram: plugin.name }}
                    size="s"
                  />
                  <span className="flex min-w-0 flex-1 flex-col">
                    <span className="truncate text-body font-medium text-ink">{plugin.name}</span>
                    {plugin.description && (
                      <span className="text-faint text-ink-3">{plugin.description}</span>
                    )}
                  </span>
                  <span className="flex-none text-faint text-ink-3">
                    {pluginStatusLabel(plugin.status)}
                  </span>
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
                        <summary className="flex items-center justify-between gap-3 text-meta font-medium text-ink">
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
                        <summary className="text-meta font-medium text-ink">{routine.name}</summary>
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
      </Beside>
    </Modal>
  );
}

/** A window about someone: who they are on the left, still, and what they bring going down beside
 * them. */
function Beside({ about, children }: { about: ReactNode; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[200px_minmax(0,1fr)] items-start gap-6 max-[640px]:grid-cols-1">
      <div {...underTheHand} className="sticky top-0 flex flex-col gap-5 pt-1 max-[640px]:static">
        {about}
      </div>
      <div className="flex min-w-0 flex-col gap-5">{children}</div>
    </div>
  );
}

export function MemberModal({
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
      size="lg"
      title={member.name}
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
      <Beside
        about={
          <TeammatePortrait
            name={member.name}
            color={member.avatar_color}
            working={member.working}
            className="mx-auto size-40"
          />
        }
      >
        <FactRows
          rows={[
            ["people", "Role", member.label || (member.is_primary ? "Primary" : "Custom")],
            ["book", "Memories", String(member.memory_count ?? 0)],
            ["bolt", "Skills", String(member.skill_count ?? savedSkills.length)],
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
                <li
                  key={skill.slug}
                  className="flex items-center justify-between gap-3 px-4 py-2.5"
                >
                  <span className="truncate text-meta font-medium text-ink">{skill.name}</span>
                  <code className="flex-none font-mono text-faint text-ink-3">/{skill.slug}</code>
                </li>
              ))}
            </ul>
          </PanelGroup>
        )}
      </Beside>
    </Modal>
  );
}
