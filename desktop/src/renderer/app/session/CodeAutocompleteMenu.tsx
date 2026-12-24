// `@file` and `/skill` autocomplete for the Atlas Code box: the trigger the caret sits in, the
// workspace files or skills that match it, and the listbox that shows them.
import { useQuery } from "@tanstack/react-query";
import { useCodeSessionSkills, useCodeWorkspaceFiles } from "../../api/code-sessions";
import { useEngine } from "../../api/engine-context";
import { skillsQuery } from "../../api/skills";
import { Icon } from "../../components/icon";
import { cn } from "../../lib/utils";

type CodeTriggerKind = "file" | "skill";

interface CodeTrigger {
  kind: CodeTriggerKind;
  start: number;
  end: number;
  query: string;
}

export interface CodeAutocompleteItem {
  /** What goes into the box after the `@` or `/`. */
  insert: string;
  detail?: string;
}

const MAX_ITEMS = 12;
const MAX_QUERY = 120;

export const SHIP_WORKFLOW_PROMPT = [
  "Ship the current changes on this branch:",
  "1. Check `git status` and `git diff` for bugs or leftover debug code, and run the relevant checks and tests.",
  "2. Stage and commit the clean changes with a clear commit message.",
  "3. Push the branch to origin.",
  "4. Open a draft pull request (or update the existing pull request) summarizing what changed and how it was verified.",
  "5. Report the pull request link and current CI check status.",
].join("\n");

interface BuiltinSlashCommand extends SkillCandidate {
  prompt: string;
}

const BUILTIN_SLASH_COMMANDS: readonly BuiltinSlashCommand[] = [
  {
    id: "ship",
    name: "ship",
    description: "Check diff, run tests, commit, push, and open a draft PR",
    detail: "Workflow · Check diff, run tests, commit, push, and open a draft PR",
    category: "Workflow",
    prompt: SHIP_WORKFLOW_PROMPT,
  },
];

const BUILTIN_SLASH_PROMPTS: Readonly<Record<string, string>> = Object.fromEntries(
  BUILTIN_SLASH_COMMANDS.map((cmd) => [cmd.id, cmd.prompt]),
);

/** The `@query` or `/query` ending at `caret`, or null when not after start/whitespace. */
export function activeCodeTrigger(text: string, caret: number): CodeTrigger | null {
  const end = Math.max(0, Math.min(text.length, Math.trunc(caret)));
  for (let i = end - 1; i >= 0 && end - i <= MAX_QUERY; i--) {
    const ch = text[i] ?? "";
    if (/\s/.test(ch)) return null;
    if (ch !== "@" && ch !== "/") continue;
    if (i > 0 && !/\s/.test(text[i - 1] ?? "")) return null;
    const query = text.slice(i + 1, end);
    if (ch === "/" && query.includes("/")) return null;
    return { kind: ch === "@" ? "file" : "skill", start: i, end, query };
  }
  return null;
}

/** Puts `@path `, `/skill `, or a built-in workflow prompt where the trigger was. */
export function applyCodeTrigger(
  text: string,
  trigger: CodeTrigger,
  insert: string,
): { text: string; caret: number } {
  const after = text.slice(trigger.end).replace(/^ /, "");
  const expanded = trigger.kind === "skill" ? BUILTIN_SLASH_PROMPTS[insert] : undefined;
  if (expanded) {
    const head = `${text.slice(0, trigger.start)}${expanded}`;
    const tail = after ? ` ${after}` : "";
    return { text: `${head}${tail}`, caret: head.length };
  }
  const sigil = trigger.kind === "file" ? "@" : "/";
  const head = `${text.slice(0, trigger.start)}${sigil}${insert} `;
  return { text: `${head}${after}`, caret: head.length };
}

function rankFiles(files: readonly string[], query: string): CodeAutocompleteItem[] {
  const q = query.toLowerCase();
  const scored: { path: string; score: number }[] = [];
  for (const path of files) {
    const lower = path.toLowerCase();
    const base = lower.slice(lower.lastIndexOf("/") + 1);
    const score = !q || base.startsWith(q) ? 0 : base.includes(q) ? 1 : lower.includes(q) ? 2 : 3;
    if (score < 3) scored.push({ path, score });
  }
  scored.sort((a, b) => a.score - b.score || a.path.length - b.path.length);
  return scored.slice(0, MAX_ITEMS).map(({ path }) => ({ insert: path }));
}

interface SkillCandidate {
  id: string;
  name: string;
  description: string;
  detail: string;
  category?: string;
}

function rankSkills(skills: readonly SkillCandidate[], query: string): CodeAutocompleteItem[] {
  const q = query.toLowerCase();
  const scored: { item: CodeAutocompleteItem; score: number }[] = [];
  for (const skill of skills) {
    const id = skill.id.toLowerCase();
    const name = skill.name.toLowerCase();
    const category = (skill.category ?? "").toLowerCase();
    const score =
      !q || id.startsWith(q) || name.startsWith(q)
        ? 0
        : id.includes(q) || name.includes(q) || (category !== "" && category.startsWith(q))
          ? 1
          : skill.description.toLowerCase().includes(q) || (category !== "" && category.includes(q))
            ? 2
            : 3;
    if (score < 3) scored.push({ item: { insert: skill.id, detail: skill.detail }, score });
  }
  scored.sort((a, b) => a.score - b.score);
  return scored.slice(0, MAX_ITEMS).map(({ item }) => item);
}

/** The matches for the trigger: workspace files for `@`, repo & profile skills for `/`. */
export function useCodeAutocomplete(
  sessionId: string | null,
  trigger: CodeTrigger | null,
  enabled: boolean,
): { items: CodeAutocompleteItem[]; loading: boolean } {
  const wantsFiles = enabled && trigger?.kind === "file";
  const wantsSkills = enabled && trigger?.kind === "skill";
  const files = useCodeWorkspaceFiles(sessionId, wantsFiles);
  const repoSkills = useCodeSessionSkills(sessionId, wantsSkills);
  const skills = useQuery({ ...skillsQuery(useEngine()), enabled: wantsSkills });
  if (!trigger || !enabled) return { items: [], loading: false };
  if (wantsFiles) {
    return { items: rankFiles(files.data?.files ?? [], trigger.query), loading: files.isPending };
  }
  if (!wantsSkills) return { items: [], loading: false };
  const combined: SkillCandidate[] = [];
  const seen = new Set<string>();
  for (const cmd of BUILTIN_SLASH_COMMANDS) {
    seen.add(cmd.id.toLowerCase());
    combined.push(cmd);
  }
  for (const skill of repoSkills.data?.skills ?? []) {
    const key = skill.name.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    const description = skill.description ?? "";
    const category = skill.category ?? "";
    const detail = category
      ? description
        ? `${category} · ${description}`
        : category
      : description;
    combined.push({
      id: skill.name,
      name: skill.name,
      description,
      detail,
      category,
    });
  }
  for (const skill of skills.data ?? []) {
    if (!skill.enabled) continue;
    const key = skill.id.toLowerCase();
    if (seen.has(key) || seen.has(skill.name.toLowerCase())) continue;
    seen.add(key);
    combined.push({
      id: skill.id,
      name: skill.name,
      description: skill.description,
      detail: skill.description,
    });
  }
  return {
    items: rankSkills(combined, trigger.query),
    loading: skills.isPending && (sessionId === null || repoSkills.isPending),
  };
}

/** What a key does in the open menu: move the choice, take it, or close the menu. */
export function codeMenuKey(
  event: { key: string; shiftKey: boolean; nativeEvent: { isComposing: boolean } },
  index: number,
  count: number,
): { index: number } | "pick" | "close" | null {
  if (event.key === "Escape") return "close";
  if (count === 0) return null;
  if (event.key === "ArrowDown") return { index: (index + 1) % count };
  if (event.key === "ArrowUp") return { index: (index - 1 + count) % count };
  const enter = event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing;
  return enter || event.key === "Tab" ? "pick" : null;
}

export function CodeAutocompleteMenu({
  items,
  activeIndex,
  kind,
  loading,
  onPick,
  onHover,
}: {
  items: readonly CodeAutocompleteItem[];
  activeIndex: number;
  kind: CodeTriggerKind;
  loading: boolean;
  onPick: (item: CodeAutocompleteItem) => void;
  onHover: (index: number) => void;
}) {
  const label = kind === "file" ? "File suggestions" : "Skill suggestions";
  if (items.length === 0)
    return loading ? (
      <div
        role="status"
        className="rounded-[10px] border border-hair bg-paper-2 px-3 py-2 text-meta text-ink-3 shadow-pop"
      >
        Looking...
      </div>
    ) : null;
  return (
    <div
      role="listbox"
      aria-label={label}
      className="flex max-h-[260px] w-full flex-col gap-0.5 overflow-y-auto overscroll-contain rounded-[10px] border border-hair bg-paper-2 p-1.5 shadow-pop"
    >
      {items.map((item, index) => {
        const active = index === activeIndex;
        return (
          <button
            key={item.insert}
            type="button"
            role="option"
            aria-selected={active}
            onMouseDown={(event) => event.preventDefault()}
            onMouseEnter={() => onHover(index)}
            onClick={() => onPick(item)}
            className={cn(
              "flex w-full items-center gap-2 rounded-inset px-2.5 py-1.5 text-left transition-colors",
              active ? "bg-paper text-ink" : "text-ink-2 hover:bg-paper hover:text-ink",
            )}
          >
            <Icon
              name={kind === "file" ? "file" : "spark"}
              size="xs"
              className={cn("flex-none", active ? "text-ink" : "text-ink-3")}
            />
            {kind === "file" ? (
              <span className="min-w-0 flex-1 truncate font-mono text-meta">{item.insert}</span>
            ) : (
              <>
                <span className="flex-none font-mono text-meta text-ink">/{item.insert}</span>
                {item.detail && (
                  <span className="min-w-0 flex-1 truncate text-meta text-ink-3">
                    {item.detail}
                  </span>
                )}
              </>
            )}
          </button>
        );
      })}
    </div>
  );
}
