// The skills this profile has: listed, read, toggled, imported, and removed via engine RPCs.
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import type { SkillReadResult, SkillView } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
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
    async importSkill(
      files: Record<string, string>,
      expectedVersion?: string | null,
    ): Promise<string | undefined> {
      const result = await engine.once("skill.import", {
        files,
        ...(expectedVersion ? { expected_version: expectedVersion } : {}),
      });
      const id = "id" in result ? result.id : undefined;
      await refresh(id);
      return id;
    },
    async removeSkill(id: string): Promise<void> {
      await engine.once("skill.remove", { id });
      await refresh(id);
    },
  };
}
