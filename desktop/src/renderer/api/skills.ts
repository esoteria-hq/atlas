// The skills this profile has: listed, read, edited, rolled back, and toggled via engine RPCs.
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  SkillFileReadResult,
  SkillFileWriteResult,
  SkillHistoryResult,
  SkillReadResult,
  SkillRollbackResult,
  SkillView,
} from "../../contract/generated";
import { answerOf, type EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";
import { kept } from "./page-copy";

export const SKILLS_KEY = ["skills"] as const;
export const skillReadKey = (id: string) => ["skills", "read", id] as const;
const skillFilesKey = (id: string) => ["skills", "file", id] as const;
const skillFileReadKey = (id: string, filePath: string) =>
  ["skills", "file", id, filePath] as const;
const skillHistoryKey = (id: string) => ["skills", "history", id] as const;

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

const skillFileReadQuery = (engine: EngineClient, id: string, filePath: string) =>
  queryOptions({
    queryKey: skillFileReadKey(id, filePath),
    queryFn: async (): Promise<SkillFileReadResult> =>
      engine.request("skill.file_read", { id, file_path: filePath }),
  });

const skillHistoryQuery = (engine: EngineClient, id: string) =>
  queryOptions({
    queryKey: skillHistoryKey(id),
    queryFn: async (): Promise<SkillHistoryResult> => engine.request("skill.history", { id }),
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

export function useSkillFileRead(id: string | null, filePath: string) {
  const engine = useEngine();
  return useQuery({
    ...skillFileReadQuery(engine, id ?? "", filePath),
    enabled: Boolean(id && filePath),
  });
}

export function useSkillHistory(id: string | null, enabled = true) {
  const engine = useEngine();
  return useQuery({
    ...skillHistoryQuery(engine, id ?? ""),
    enabled: Boolean(id) && enabled,
  });
}

export function useSkillActions() {
  const engine = useEngine();
  const queries = useQueryClient();
  const refresh = async (id?: string) => {
    await queries.invalidateQueries({ queryKey: SKILLS_KEY });
    if (id) {
      await queries.invalidateQueries({ queryKey: skillReadKey(id) });
      await queries.invalidateQueries({ queryKey: skillFilesKey(id) });
      await queries.invalidateQueries({ queryKey: skillHistoryKey(id) });
    }
  };
  return {
    async setEnabled(id: string, enabled: boolean): Promise<void> {
      await engine.once("skill.enable", { id, enabled });
      await refresh(id);
    },
    async importSkill(files: Record<string, string>): Promise<string> {
      const result = answerOf(await engine.once("skill.import", { files }));
      await refresh(result.id);
      return result.id;
    },
    async removeSkill(id: string): Promise<void> {
      await engine.once("skill.remove", { id });
      await refresh(id);
    },
    async writeFile(
      id: string,
      filePath: string,
      options: {
        content?: string;
        contentBase64?: string;
        openedSha256?: string | null;
        summary?: string;
      },
    ): Promise<SkillFileWriteResult["outcome"]> {
      const result = answerOf(
        await engine.once("skill.file_write", {
          id,
          file_path: filePath,
          ...(options.content !== undefined ? { content: options.content } : {}),
          ...(options.contentBase64 !== undefined ? { content_base64: options.contentBase64 } : {}),
          ...(options.openedSha256 !== undefined ? { opened_sha256: options.openedSha256 } : {}),
          ...(options.summary ? { summary: options.summary } : {}),
        }),
      ).outcome;
      if (result.status === "saved") await refresh(id);
      return result;
    },
    async deleteFile(
      id: string,
      filePath: string,
      options?: { openedSha256?: string | null; summary?: string },
    ): Promise<SkillFileWriteResult["outcome"]> {
      const result = answerOf(
        await engine.once("skill.file_delete", {
          id,
          file_path: filePath,
          ...(options?.openedSha256 !== undefined ? { opened_sha256: options.openedSha256 } : {}),
          ...(options?.summary ? { summary: options.summary } : {}),
        }),
      ).outcome;
      if (result.status === "saved") await refresh(id);
      return result;
    },
    async rollback(id: string, revisionId: string): Promise<SkillRollbackResult> {
      const result = answerOf(await engine.once("skill.rollback", { id, revision_id: revisionId }));
      await refresh(id);
      return result;
    },
  };
}
