// React Query hooks and mutations for Atlas Code sessions (`code_session.*`) and git workspace
// operations (`code_git.*`).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  CodeDeviceConnectSshParams,
  CodeDeviceCreateNodeCommandParams,
  CodeDeviceDisconnectSshParams,
  CodeSessionCreateParams,
  CodeSessionGitActionParams,
  CodeSessionGrantParams,
  CodeSessionRestoreCheckpointParams,
  CodeSessionRunCommandParams,
  CodeSessionUpdateParams,
} from "../../contract/generated";
import { useEngine } from "./engine-context";
import { followed } from "./followed-pages";

const CODE_SESSION_KEY = (sessionId: string | null) => ["code_session", sessionId ?? ""] as const;
const CODE_SESSION_LIST_KEY = ["code_session.list"] as const;
const CODE_GIT_STATUS_KEY = (sessionId: string | null) =>
  ["code_git.status", sessionId ?? ""] as const;
const CODE_GIT_DIFF_KEY = (sessionId: string | null, path: string | null, staged: boolean) =>
  ["code_git.diff", sessionId ?? "", path ?? "", staged] as const;
const CODE_GIT_WORKTREES_KEY = (sessionId: string | null) =>
  ["code_git.worktrees", sessionId ?? ""] as const;
const CODE_GIT_REPOS_KEY = (root: string | null, deviceId: string | null = null) =>
  ["code_git.repos", root ?? "", deviceId ?? ""] as const;
const CODE_DEVICES_KEY = ["code_device.list"] as const;

export function useCodeSession(sessionId: string | null) {
  const engine = useEngine();
  return useQuery({
    queryKey: CODE_SESSION_KEY(sessionId),
    queryFn: async () => {
      if (!sessionId) return null;
      const result = await engine.request("code_session.get", { session_id: sessionId });
      return result.session ?? null;
    },
    enabled: sessionId !== null,
    staleTime: 10_000,
  });
}

export function useCodeSessionList(enabled = true) {
  const engine = useEngine();
  return useQuery({
    queryKey: CODE_SESSION_LIST_KEY,
    queryFn: async () => {
      const result = await engine.request("code_session.list", { limit: 100 });
      return result.sessions;
    },
    enabled,
    ...followed(["chats"]),
  });
}

export function useCodeGitStatus(sessionId: string | null, enabled = true) {
  const engine = useEngine();
  return useQuery({
    queryKey: CODE_GIT_STATUS_KEY(sessionId),
    queryFn: () => engine.request("code_git.status", { session_id: sessionId ?? "" }),
    enabled: enabled && sessionId !== null,
    staleTime: 5_000,
  });
}

export function useCodeGitDiff(
  sessionId: string | null,
  options: { path?: string | null; staged?: boolean; enabled?: boolean } = {},
) {
  const engine = useEngine();
  const path = options.path ?? null;
  const staged = options.staged ?? false;
  return useQuery({
    queryKey: CODE_GIT_DIFF_KEY(sessionId, path, staged),
    queryFn: () =>
      engine.request("code_git.diff", {
        session_id: sessionId ?? "",
        ...(path ? { path } : {}),
        staged,
      }),
    enabled: (options.enabled ?? true) && sessionId !== null,
    staleTime: 5_000,
  });
}

export function useCodeGitWorktrees(sessionId: string | null, enabled = true) {
  const engine = useEngine();
  return useQuery({
    queryKey: CODE_GIT_WORKTREES_KEY(sessionId),
    queryFn: () => engine.request("code_git.worktrees", { session_id: sessionId ?? "" }),
    enabled: enabled && sessionId !== null,
    staleTime: 15_000,
  });
}

export function useCodeGitRepos(
  root: string | null = null,
  enabled = true,
  deviceId: string | null = null,
) {
  const engine = useEngine();
  return useQuery({
    queryKey: CODE_GIT_REPOS_KEY(root, deviceId),
    queryFn: async () => {
      const result = await engine.request("code_git.repos", {
        ...(root ? { root } : {}),
        ...(deviceId ? { device_id: deviceId } : {}),
        limit: 50,
      });
      return result.repos;
    },
    enabled,
    staleTime: 30_000,
  });
}

/** Connected Atlas Code machines, imported `~/.ssh/config` hosts, and manual pairing hint. */
export function useCodeDevices(enabled = true) {
  const engine = useEngine();
  return useQuery({
    queryKey: CODE_DEVICES_KEY,
    queryFn: async () => {
      const result = await engine.request("code_device.list", {});
      return {
        devices: result.devices ?? [],
        ssh_hosts: result.ssh_hosts ?? [],
        manual_command: result.manual_command ?? "",
      };
    },
    enabled,
    staleTime: 10_000,
  });
}

/** Connect an SSH host via reverse tunnel and headless `atlas node` worker. */
export function useConnectSshDevice() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (params: Omit<CodeDeviceConnectSshParams, "request_key">) =>
      engine.once("code_device.connect_ssh", params),
    onSuccess: () => {
      void queries.invalidateQueries({ queryKey: CODE_DEVICES_KEY });
      void queries.invalidateQueries({ queryKey: ["code_git.repos"] });
    },
  });
}

/** Disconnect a managed SSH tunnel and stop its remote `atlas node` worker. */
export function useDisconnectSshDevice() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (params: Omit<CodeDeviceDisconnectSshParams, "request_key">) =>
      engine.once("code_device.disconnect_ssh", params),
    onSuccess: () => {
      void queries.invalidateQueries({ queryKey: CODE_DEVICES_KEY });
    },
  });
}

/** Mint a dedicated per-device token and copyable `atlas node` command for manual pairing. */
export function useCreateNodeCommand() {
  const engine = useEngine();
  return useMutation({
    mutationFn: (params: Omit<CodeDeviceCreateNodeCommandParams, "request_key">) =>
      engine.once("code_device.create_node_command", params),
  });
}

export function useCodeSessionCreate() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (params: Omit<CodeSessionCreateParams, "request_key">) =>
      engine.once("code_session.create", params),
    onSuccess: (res) => {
      if ("session" in res) {
        queries.setQueryData(CODE_SESSION_KEY(res.session.session_id), res.session);
      }
      void queries.invalidateQueries({ queryKey: CODE_SESSION_LIST_KEY });
      void queries.invalidateQueries({ queryKey: ["code_git.repos"] });
    },
  });
}

export function useCodeSessionUpdate() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (params: Omit<CodeSessionUpdateParams, "request_key">) =>
      engine.once("code_session.update", params),
    onSuccess: (res) => {
      if ("session" in res) {
        const sid = res.session.session_id;
        queries.setQueryData(CODE_SESSION_KEY(sid), res.session);
        void queries.invalidateQueries({ queryKey: CODE_GIT_STATUS_KEY(sid) });
        void queries.invalidateQueries({ queryKey: CODE_GIT_WORKTREES_KEY(sid) });
        void queries.invalidateQueries({ queryKey: CODE_SESSION_MODELS_KEY(sid) });
      }
      void queries.invalidateQueries({ queryKey: CODE_SESSION_LIST_KEY });
    },
  });
}

export function useCodeSessionDetach() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (sessionId: string) =>
      engine.once("code_session.detach", { session_id: sessionId }),
    onSuccess: (_res, sessionId) => {
      queries.setQueryData(CODE_SESSION_KEY(sessionId), null);
      void queries.invalidateQueries({ queryKey: CODE_SESSION_LIST_KEY });
    },
  });
}

export function useCodeGitAction() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (params: Omit<CodeSessionGitActionParams, "request_key">) =>
      engine.once("code_git.action", params),
    onSuccess: (_res, params) => {
      const sid = params.session_id ?? null;
      if (sid) {
        void queries.invalidateQueries({ queryKey: CODE_GIT_STATUS_KEY(sid) });
        void queries.invalidateQueries({ queryKey: ["code_git.diff", sid] });
        void queries.invalidateQueries({ queryKey: CODE_GIT_WORKTREES_KEY(sid) });
        void queries.invalidateQueries({ queryKey: CODE_SESSION_KEY(sid) });
      }
      void queries.invalidateQueries({ queryKey: CODE_SESSION_LIST_KEY });
    },
  });
}

const CODE_GIT_FILES_KEY = (sessionId: string | null) =>
  ["code_git.files", sessionId ?? ""] as const;
const CODE_SESSION_SKILLS_KEY = (sessionId: string | null) =>
  ["code_session.skills", sessionId ?? ""] as const;
const CODE_SESSION_CHECKPOINTS_KEY = (sessionId: string | null) =>
  ["code_session.checkpoints", sessionId ?? ""] as const;
const CODE_SESSION_HARNESSES_KEY = (sessionId: string | null) =>
  ["code_session.harnesses", sessionId ?? ""] as const;
const CODE_SESSION_MODELS_KEY = (sessionId: string | null) =>
  ["code_session.models", sessionId ?? ""] as const;

/** The workspace's tracked and untracked file paths, for `@file` autocomplete in the box. */
export function useCodeWorkspaceFiles(sessionId: string | null, enabled = true) {
  const engine = useEngine();
  return useQuery({
    queryKey: CODE_GIT_FILES_KEY(sessionId),
    queryFn: () => engine.request("code_git.files", { session_id: sessionId ?? "", limit: 300 }),
    enabled: enabled && sessionId !== null,
    staleTime: 15_000,
  });
}

/** Repo-local hierarchical coding skills, for `/skill` autocomplete in the box. */
export function useCodeSessionSkills(sessionId: string | null, enabled = true) {
  const engine = useEngine();
  return useQuery({
    queryKey: CODE_SESSION_SKILLS_KEY(sessionId),
    queryFn: () => engine.request("code_session.skills", { session_id: sessionId ?? "" }),
    enabled: enabled && sessionId !== null,
    staleTime: 30_000,
  });
}

/** A command the user types into the Terminal tab, run in the session's workspace. */
export function useCodeRunCommand() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (params: Omit<CodeSessionRunCommandParams, "request_key">) =>
      engine.once("code_session.run_command", params),
    onSuccess: (_res, params) => {
      void queries.invalidateQueries({ queryKey: CODE_GIT_STATUS_KEY(params.session_id) });
      void queries.invalidateQueries({ queryKey: ["code_git.diff", params.session_id] });
      void queries.invalidateQueries({ queryKey: CODE_GIT_FILES_KEY(params.session_id) });
    },
  });
}

/** Turn-level workspace checkpoints recorded before each Atlas Code turn, newest first. */
export function useCodeSessionCheckpoints(sessionId: string | null, enabled = true) {
  const engine = useEngine();
  return useQuery({
    queryKey: CODE_SESSION_CHECKPOINTS_KEY(sessionId),
    queryFn: () => engine.request("code_session.checkpoints", { session_id: sessionId ?? "" }),
    enabled: enabled && sessionId !== null,
    staleTime: 10_000,
  });
}

/** Restore the session's workspace back to a previously snapshotted turn checkpoint. */
export function useCodeRestoreCheckpoint() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (params: Omit<CodeSessionRestoreCheckpointParams, "request_key">) =>
      engine.once("code_session.restore_checkpoint", params),
    onSuccess: (_res, params) => {
      void queries.invalidateQueries({ queryKey: CODE_GIT_STATUS_KEY(params.session_id) });
      void queries.invalidateQueries({ queryKey: ["code_git.diff", params.session_id] });
      void queries.invalidateQueries({ queryKey: CODE_GIT_FILES_KEY(params.session_id) });
      void queries.invalidateQueries({ queryKey: CODE_SESSION_CHECKPOINTS_KEY(params.session_id) });
    },
  });
}

/** Record a session-scoped allow rule (`Allow for session`) for an Atlas Code session. */
export function useCodeSessionGrant() {
  const engine = useEngine();
  return useMutation({
    mutationFn: (params: Omit<CodeSessionGrantParams, "request_key">) =>
      engine.once("code_session.grant", params),
  });
}

/** Built-in Atlas Code and pluggable external coding harnesses with local installation status. */
export function useCodeHarnesses(sessionId: string | null, enabled = true) {
  const engine = useEngine();
  return useQuery({
    queryKey: CODE_SESSION_HARNESSES_KEY(sessionId),
    queryFn: async () => {
      const result = await engine.request("code_session.harnesses", {
        ...(sessionId ? { session_id: sessionId } : {}),
      });
      return result.harnesses ?? [];
    },
    enabled,
    staleTime: 30_000,
  });
}

/** Selectable writer and reviewer models from connected subscriptions, saved keys, and API keys. */
export function useCodeModels(sessionId: string | null, enabled = true) {
  const engine = useEngine();
  return useQuery({
    queryKey: CODE_SESSION_MODELS_KEY(sessionId),
    queryFn: () =>
      engine.request("code_session.models", {
        ...(sessionId ? { session_id: sessionId } : {}),
      }),
    enabled,
    staleTime: 15_000,
  });
}
