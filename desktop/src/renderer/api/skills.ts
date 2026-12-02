// The skills this profile has, as the work areas read them (FIX-SPEC-R6 S6): only to tell which
// starters can be listed (`startersFor` in app/work/areas.ts). The app never shows a skill itself
// (ADR 2026-10-12): no name, description or file of one reaches the page. Kept by the page copy.
import { queryOptions, useQuery } from "@tanstack/react-query";
import type { SkillView } from "../../contract/generated";
import { useEngine } from "./engine-context";
import type { EngineClient } from "../../shared/engine-client";
import { kept } from "./page-copy";

export const SKILLS_KEY = ["skills"] as const;

/** What a starter rests on: a skill's name (its package's front matter `name`, which a starter's
 * `skill` names), its id as the engine keeps it (`<origin>:<path>`, `bundled:sales-inbox`),
 * whether it is on, and its problem. */
export type SkillState = Pick<SkillView, "id" | "name" | "enabled" | "problem">;

export const skillsQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: SKILLS_KEY,
    queryFn: async (): Promise<SkillState[]> =>
      (await engine.request("skill.list", {})).skills.map(({ id, name, enabled, problem }) => ({
        id,
        name,
        enabled,
        problem,
      })),
    ...kept,
  });

export function useSkills() {
  return useQuery(skillsQuery(useEngine()));
}
