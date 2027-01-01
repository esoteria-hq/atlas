// Read-only preview modal for skills opened from clickable skill pills in chat replies.
import { useQuery } from "@tanstack/react-query";
import { use } from "react";
import type { SkillReadResult } from "../../../contract/generated";
import { EngineContext } from "../../api/engine-context";
import { skillReadQuery, skillsQuery } from "../../api/skills";
import { Icon } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { Modal } from "../../components/modal";
import { Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";

function displaySkillTitle(name: string): string {
  const words = name.replaceAll("-", " ").trim();
  return words ? words.slice(0, 1).toUpperCase() + words.slice(1) : name;
}

function stripSkillFrontmatter(raw: string): string {
  return raw.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n*/, "").trim() || raw;
}

function sourceLabelOf(skill: Pick<SkillReadResult, "origin" | "kind">): string {
  if (skill.kind === "personal" || skill.origin === "personal") return "Personal";
  if (skill.kind === "template") return "Role workflow";
  if (skill.kind === "connector") return "Connector";
  if (skill.origin === "bundled") return "Built-in";
  return skill.origin ? skill.origin.slice(0, 1).toUpperCase() + skill.origin.slice(1) : "Skill";
}

export function SkillPreviewModal({
  skillId,
  fallbackLabel,
  onClose,
}: {
  skillId: string;
  fallbackLabel: string;
  onClose: () => void;
}) {
  const engine = use(EngineContext);
  const hasOrigin = skillId.includes(":");

  const listQuery = useQuery({
    ...(engine ? skillsQuery(engine) : { queryKey: ["skills"] as const, queryFn: async () => [] }),
    enabled: Boolean(engine) && !hasOrigin,
    retry: false,
  });

  const resolvedId = hasOrigin
    ? skillId
    : (listQuery.data?.find((entry) => entry.id === skillId || entry.name === skillId)?.id ?? null);

  const readQuery = useQuery({
    ...(engine && resolvedId
      ? skillReadQuery(engine, resolvedId)
      : {
          queryKey: ["skills", "read", resolvedId ?? skillId] as const,
          queryFn: async () => {
            throw new Error("Skill not found.");
          },
        }),
    enabled: Boolean(engine && resolvedId),
    retry: false,
  });

  const skill = readQuery.data ?? null;
  const loading =
    Boolean(engine) &&
    ((!hasOrigin && listQuery.isPending) || (Boolean(resolvedId) && readQuery.isPending));
  const missingBare = !hasOrigin && !listQuery.isPending && resolvedId === null;
  const failed = !engine || missingBare || readQuery.isError || (!loading && !skill);

  const title = skill ? displaySkillTitle(skill.name) : fallbackLabel || skillId;

  return (
    <Modal
      size="lg"
      title={title}
      sub={
        skill ? (
          <div className="flex flex-wrap items-center gap-2 text-faint text-ink-3">
            <code className="font-mono">/{skill.name}</code>
            {skill.category && (
              <>
                <span aria-hidden="true">·</span>
                <span>{skill.category}</span>
              </>
            )}
          </div>
        ) : undefined
      }
      onClose={onClose}
      foot={
        <Button type="button" variant="primary" onClick={onClose}>
          Done
        </Button>
      }
    >
      {loading ? (
        <Skeleton rows={4} />
      ) : failed || !skill ? (
        <p role="alert" className="m-0 text-body text-ink-3">
          Couldn&apos;t load this skill.
        </p>
      ) : (
        <div className="flex flex-col gap-4">
          {skill.description && <p className="m-0 text-body text-ink-2">{skill.description}</p>}
          <div className="flex flex-wrap items-center gap-2 text-faint text-ink-3">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-paper px-2.5 py-0.5 text-ink-2 shadow-line">
              <Icon name="book" size="xs" className="text-ink-3" />
              <span>{sourceLabelOf(skill)}</span>
            </span>
            {skill.origin && (
              <span className="inline-flex items-center gap-1 rounded-full bg-paper px-2.5 py-0.5 font-mono text-ink-3 shadow-line">
                {skill.origin}
              </span>
            )}
          </div>
          <div className="flex flex-col gap-1.5">
            <span className="text-faint font-medium text-ink-3">Instructions (SKILL.md)</span>
            <section
              aria-label="Skill file view"
              className="rounded-paper bg-paper p-3.5 text-meta text-ink-2 shadow-line"
            >
              <Markdown text={stripSkillFrontmatter(skill.content)} />
            </section>
          </div>
        </div>
      )}
    </Modal>
  );
}
