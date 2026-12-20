// React Query hooks for importing Claude Code and Codex MCP servers, skills, and recent chats
// (`code_import.scan`, `code_import.apply`).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  CodeImportApplyParams,
  CodeImportScanResult,
  CodeImportSourceFilter,
} from "../../contract/generated";
import { MCP_KEY } from "./custom-mcp";
import { useEngine } from "./engine-context";
import { SKILLS_KEY } from "./skills";

const CODE_IMPORT_SCAN_KEY = (
  workspaceRoot: string | null,
  source: CodeImportSourceFilter = "all",
) => ["code_import.scan", workspaceRoot ?? "", source] as const;

/** Scan local Claude Code and Codex configurations for importable items. */
export function useCodeImportScan(
  workspaceRoot: string | null = null,
  enabled = true,
  source: CodeImportSourceFilter = "all",
) {
  const engine = useEngine();
  return useQuery({
    queryKey: CODE_IMPORT_SCAN_KEY(workspaceRoot, source),
    queryFn: (): Promise<CodeImportScanResult> =>
      engine.request("code_import.scan", {
        source,
        ...(workspaceRoot ? { workspace_root: workspaceRoot } : {}),
      }),
    enabled,
    staleTime: 0,
  });
}

/** Import selected MCP servers, skills, and recent chats into Atlas. */
export function useCodeImportApply() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (params: Omit<CodeImportApplyParams, "request_key">) =>
      engine.once("code_import.apply", params),
    onSuccess: () => {
      void queries.invalidateQueries({ queryKey: ["code_import.scan"] });
      void queries.invalidateQueries({ queryKey: ["code_session.list"] });
      void queries.invalidateQueries({ queryKey: ["code_session.skills"] });
      void queries.invalidateQueries({ queryKey: MCP_KEY });
      void queries.invalidateQueries({ queryKey: SKILLS_KEY });
    },
  });
}
