// Slash-command (`/skill`) autocomplete menu and pinned skill chips for Composer.
import type { SkillView } from "../../../contract/generated";
import { useSkills } from "../../api/skills";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";

interface SlashSkillRange {
  start: number;
  end: number;
  query: string;
}

const MAX_QUERY_LENGTH = 40;
const MAX_SUGGESTIONS = 12;

function validSlashPrefix(ch: string | undefined): boolean {
  return ch === undefined || /\s/.test(ch);
}

/** Finds an active `/query` token ending at `caret`, or null when outside a slash trigger. */
export function activeSlashSkill(text: string, caret: number): SlashSkillRange | null {
  if (!Number.isFinite(caret)) return null;
  const end = Math.max(0, Math.min(text.length, Math.trunc(caret)));
  if (end === 0) return null;

  for (let i = end - 1; i >= 0; i--) {
    const ch = text[i];
    if (ch === "\n" || ch === "\r" || ch === " " || ch === "\t") return null;
    if (ch === "/") {
      if (!validSlashPrefix(text[i - 1])) return null;
      const query = text.slice(i + 1, end);
      if (query.length > MAX_QUERY_LENGTH) return null;
      return { start: i, end, query };
    }
    if (end - i > MAX_QUERY_LENGTH + 1) return null;
  }
  return null;
}

/** Removes `[range.start, range.end)` cleanly when a slash skill is pinned as a chip. */
export function removeSlashTrigger(
  text: string,
  range: SlashSkillRange,
): { text: string; caret: number } {
  const start = Math.max(0, Math.min(text.length, range.start));
  const end = Math.max(start, Math.min(text.length, range.end));
  const before = text.slice(0, start);
  const after = text.slice(end);
  if (before.endsWith(" ") && after.startsWith(" ")) {
    return { text: `${before}${after.slice(1)}`, caret: before.length };
  }
  if (!before && after.startsWith(" ")) {
    return { text: after.slice(1), caret: 0 };
  }
  return { text: `${before}${after}`, caret: before.length };
}

/** Human-readable origin badge for a skill row or chip. */
function skillOriginLabel(skill: Pick<SkillView, "origin" | "connector">): string {
  if (skill.origin === "personal") return "Personal";
  if (skill.connector) return skill.connector;
  return "Atlas";
}

function matchSkillScore(skill: SkillView, q: string): number | null {
  const name = skill.name.toLowerCase();
  if (name === q) return 0;
  if (name.startsWith(q)) return 1;
  if (name.includes(q)) return 2;
  const desc = skill.description.toLowerCase();
  if (desc.includes(q)) return 3;
  return null;
}

/** Filters enabled skills from `useSkills()` for the `/` slash-command picker. */
export function useSlashSkills(query: string, open: boolean): SkillView[] {
  const read = useSkills();
  if (!open) return [];
  const enabled = (read.data ?? []).filter((skill) => skill.enabled && !skill.problem);
  const q = query.trim().toLowerCase();
  if (!q) return enabled.slice(0, MAX_SUGGESTIONS);
  return enabled
    .map((skill, index) => ({ skill, index, score: matchSkillScore(skill, q) }))
    .filter((entry): entry is { skill: SkillView; index: number; score: number } => {
      return entry.score !== null;
    })
    .sort((a, b) => a.score - b.score || a.index - b.index)
    .slice(0, MAX_SUGGESTIONS)
    .map((entry) => entry.skill);
}

export function SlashSkillMenu({
  open,
  items,
  activeIndex,
  pinnedIds,
  onHoverIndex,
  onSelect,
  query,
}: {
  open: boolean;
  items: readonly SkillView[];
  activeIndex: number;
  pinnedIds: ReadonlySet<string>;
  onHoverIndex: (index: number) => void;
  onSelect: (skill: SkillView) => void;
  query: string;
}) {
  if (!open) return null;

  const trimmed = query.trim();
  if (items.length === 0) {
    return (
      <div
        role="listbox"
        aria-label="Skill suggestions"
        className="w-full rounded-[14px] border border-hair bg-paper-2 px-3 py-2.5 text-meta text-ink-3 shadow-(--shadow-pop)"
      >
        {trimmed ? `No matching skills for /${trimmed}` : "No enabled skills available."}
      </div>
    );
  }

  return (
    <div
      role="listbox"
      aria-label="Skill suggestions"
      className="flex max-h-[280px] w-full flex-col gap-0.5 overflow-y-auto overscroll-contain rounded-[14px] border border-hair bg-paper-2 p-1.5 shadow-(--shadow-pop)"
    >
      <div aria-hidden="true" className="px-2.5 pt-1 pb-1 text-meta font-medium text-ink-3">
        Skills
      </div>
      {items.map((skill, index) => {
        const active = index === activeIndex;
        const pinned = pinnedIds.has(skill.id);
        return (
          <button
            key={skill.id}
            type="button"
            role="option"
            aria-selected={active}
            onMouseDown={(event) => event.preventDefault()}
            onMouseEnter={() => onHoverIndex(index)}
            onClick={() => onSelect(skill)}
            className={cn(
              "flex w-full items-center gap-2.5 rounded-inset px-2.5 py-1.5 text-left transition-colors",
              active
                ? "bg-paper text-ink"
                : "text-ink-2 [@media(hover:hover)]:hover:bg-paper [@media(hover:hover)]:hover:text-ink",
            )}
          >
            <Icon
              name="book"
              size="s"
              className={cn("flex-none", active ? "text-ink" : "text-ink-3")}
            />
            <span className="flex min-w-0 flex-1 flex-col">
              <span className="truncate font-mono text-meta font-medium text-ink">
                /{skill.name}
              </span>
              {skill.description && (
                <span className="truncate text-meta text-ink-3">{skill.description}</span>
              )}
            </span>
            <span
              className={cn(
                "flex-none rounded-full border px-2 py-0.5 text-faint font-medium",
                active ? "border-hair bg-paper-2 text-ink-2" : "border-hair-2 bg-paper text-ink-3",
              )}
            >
              {skillOriginLabel(skill)}
            </span>
            {pinned && <Icon name="check" size="xs" className="flex-none text-ink-2" />}
          </button>
        );
      })}
    </div>
  );
}

export function PinnedSkillChips({
  skills,
  onRemove,
}: {
  skills: readonly SkillView[];
  onRemove: (id: string) => void;
}) {
  if (skills.length === 0) return null;
  return (
    <div
      role="list"
      aria-label="Pinned skills"
      className="flex flex-wrap items-center gap-1.5 px-3.5 pt-2"
    >
      {skills.map((skill) => (
        <span
          key={skill.id}
          role="listitem"
          className="inline-flex max-w-[240px] items-center gap-1 rounded-full border border-hair bg-paper py-0.5 pr-1 pl-2 text-faint font-medium text-ink"
        >
          <Icon name="book" size="xs" className="flex-none text-ink-3" />
          <span className="truncate font-mono">/{skill.name}</span>
          <Button
            type="button"
            variant="faint"
            size="icon-xs"
            aria-label={`Remove skill ${skill.name}`}
            onClick={() => onRemove(skill.id)}
          >
            <Icon name="x" size="xs" />
          </Button>
        </span>
      ))}
    </div>
  );
}
