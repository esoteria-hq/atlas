// Default FakeEngine handlers for Atlas Code sessions and their git workspaces (`code_session.*`,
// `code_git.*`): an empty engine with no bound sessions, whose changes are not mocked.
import type { Handler } from "./fake-approval-cards-engine";

export type CodeSessionMethods =
  | "code_session.create"
  | "code_session.get"
  | "code_session.list"
  | "code_session.update"
  | "code_session.detach"
  | "code_session.run_command"
  | "code_session.skills"
  | "code_session.checkpoints"
  | "code_session.restore_checkpoint"
  | "code_session.grant"
  | "code_session.harnesses"
  | "code_session.models"
  | "code_git.status"
  | "code_git.diff"
  | "code_git.worktrees"
  | "code_git.action"
  | "code_git.files"
  | "code_git.repos"
  | "code_import.scan"
  | "code_import.apply"
  | "code_device.list"
  | "code_device.connect_ssh"
  | "code_device.disconnect_ssh"
  | "code_device.create_node_command"
  | "code_pr.status"
  | "code_pr.create"
  | "code_pr.reply"
  | "code_pr.resolve_thread"
  | "code_pr.merge";

const NOT_MOCKED = { code: -32000, message: "Not mocked in unit test." };

export const codeSessionHandlers: { [M in CodeSessionMethods]: Handler<M> } = {
  "code_session.create": (params, { answer }) =>
    answer({
      session: {
        session_id: params.session_id ?? "code-session",
        workspace_root: params.workspace_root,
        device_id: params.device_id ?? null,
        approval_mode: params.approval_mode ?? "ask",
      },
      epoch: "fake-epoch",
    }),
  "code_session.get": (_params, { answer }) => answer({ session: null }),
  "code_session.list": (_params, { answer }) => answer({ sessions: [] }),
  "code_session.update": (_params, { refuse }) => refuse(NOT_MOCKED),
  "code_session.detach": (_params, { answer }) => answer({ detached: false }),
  "code_session.run_command": (params, { answer }) =>
    answer({
      command: params.command,
      exit_code: 0,
      output: "",
      timed_out: false,
      truncated: false,
      sandboxed: true,
      spilled_path: null,
    }),
  "code_session.skills": (_params, { answer }) => answer({ categories: [], skills: [] }),
  "code_session.checkpoints": (_params, { answer }) => answer({ checkpoints: [] }),
  "code_session.restore_checkpoint": (params, { answer }) =>
    answer({
      restored: true,
      checkpoint_id: params.checkpoint_id,
      tree_sha: "fake-tree",
      summary: "Restored checkpoint.",
    }),
  "code_session.grant": (params, { answer }) =>
    answer({
      granted: true,
      session_id: params.session_id,
      scope: params.scope,
      pattern: params.pattern,
    }),
  "code_session.harnesses": (_params, { answer }) =>
    answer({
      harnesses: [{ id: "atlas", name: "Atlas Code", kind: "atlas", installed: true }],
    }),
  "code_session.models": (_params, { answer }) =>
    answer({
      default_model: "gpt-6-luna",
      default_label: "GPT-6 Luna",
      default_source_label: "Profile default",
      suggested_advisor_model: "claude-opus-5-5",
      models: [
        {
          id: "gpt-6-luna",
          label: "GPT-6 Luna",
          family: "openai",
          source: "profile_default",
          source_label: "Profile default",
          is_default: true,
        },
      ],
    }),
  "code_git.status": (params, { answer }) => answer({ root: params.workspace_root ?? "" }),
  "code_git.diff": (params, { answer }) => answer({ root: params.workspace_root ?? "", diff: "" }),
  "code_git.worktrees": (params, { answer }) => answer({ root: params.workspace_root ?? "" }),
  "code_git.action": (_params, { refuse }) => refuse(NOT_MOCKED),
  "code_git.files": (_params, { answer }) => answer({ files: [], truncated: false }),
  "code_git.repos": (_params, { answer }) => answer({ repos: [] }),
  "code_import.scan": (_params, { answer }) => answer({ mcp_servers: [], skills: [], chats: [] }),
  "code_import.apply": (_params, { answer }) =>
    answer({
      imported: { mcp_servers: 0, skills: 0, chats: 0 },
      skipped: { mcp_servers: 0, skills: 0, chats: 0 },
      errors: [],
    }),
  "code_device.list": (_params, { answer }) =>
    answer({
      devices: [
        {
          device_id: null,
          name: "This computer",
          platform: "macos",
          kind: "local",
          online: true,
        },
      ],
      ssh_hosts: [],
      manual_command: "atlas connect --new --name <machine> --ssh",
    }),
  "code_device.connect_ssh": (params, { answer }) =>
    answer({
      device: {
        device_id: `ssh-${params.host}`,
        name: params.name ?? params.host,
        platform: "linux",
        kind: "ssh",
        online: true,
        ssh_host: params.host,
      },
    }),
  "code_device.disconnect_ssh": (_params, { answer }) => answer({ disconnected: true }),
  "code_device.create_node_command": (params, { answer }) =>
    answer({
      command: `ATLAS_NODE_TOKEN=test atlas node --name ${params.name}`,
      token_id: "tok-fake",
      server_url: "http://127.0.0.1:8700",
    }),
  "code_pr.status": (_params, { answer }) =>
    answer({
      status: "no_pr",
      branch: "main",
      default_base_branch: "main",
      repo: "",
      checks: [],
      threads: [],
    }),
  "code_pr.create": (_params, { refuse }) => refuse(NOT_MOCKED),
  "code_pr.reply": (_params, { refuse }) => refuse(NOT_MOCKED),
  "code_pr.resolve_thread": (_params, { refuse }) => refuse(NOT_MOCKED),
  "code_pr.merge": (_params, { refuse }) => refuse(NOT_MOCKED),
};
