// The skills this profile has: listed, read, toggled, and imported via engine RPCs.
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import type { SkillImportParams, SkillReadResult, SkillView } from "../../contract/generated";
import { AlreadyDone, type EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";
import { kept } from "./page-copy";

export const SKILLS_KEY = ["skills"] as const;
export const skillReadKey = (id: string) => ["skills", "read", id] as const;

/** What a starter rests on: a subset of `SkillView` kept for existing starter callers. */
export type SkillState = Pick<SkillView, "id" | "name" | "enabled" | "problem">;

export const skillsQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: SKILLS_KEY,
    queryFn: async (): Promise<SkillView[]> => (await engine.request("skill.list", {})).skills,
    ...kept,
  });

export const skillReadQuery = (engine: EngineClient, id: string) =>
  queryOptions({
    queryKey: skillReadKey(id),
    queryFn: async (): Promise<SkillReadResult> => engine.request("skill.read", { id }),
    ...kept,
  });

export function useSkills() {
  return useQuery(skillsQuery(useEngine()));
}

export function useSkillRead(id: string | null) {
  const engine = useEngine();
  return useQuery({
    ...skillReadQuery(engine, id ?? ""),
    enabled: Boolean(id),
  });
}

/** Formats a SKILL.md document with YAML frontmatter and markdown instructions. */
export function buildSkillMarkdown(
  name: string,
  description: string,
  instructions: string,
): string {
  const cleanName = name.trim().replace(/\r?\n/g, " ");
  const cleanDesc = description.trim().replace(/\r?\n/g, " ");
  const cleanBody = instructions.trim();
  return `---\nname: ${cleanName}\ndescription: ${cleanDesc}\n---\n\n${cleanBody}\n`;
}

/** Encodes UTF-8 markdown text as base64 for `skill.import`. */
export function encodeSkillBase64(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary);
}

export function useSkillActions() {
  const engine = useEngine();
  const queries = useQueryClient();
  const refresh = async (id?: string) => {
    await queries.invalidateQueries({ queryKey: SKILLS_KEY });
    if (id) await queries.invalidateQueries({ queryKey: skillReadKey(id) });
  };
  return {
    async setEnabled(id: string, enabled: boolean): Promise<void> {
      await engine.once("skill.enable", { id, enabled });
      await refresh(id);
    },
    async importSkill(params: SkillImportParams): Promise<string | null> {
      const res = await engine.once("skill.import", params);
      const id = res instanceof AlreadyDone ? null : res.id;
      await refresh(id ?? undefined);
      return id;
    },
  };
}
