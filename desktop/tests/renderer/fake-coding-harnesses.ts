// Stateful coding harness RPC mock for renderer Settings tests (`coding_harness.*`), with the
// default Atlas Code session and git workspace handlers (`fake-code-sessions.ts`).
import type { Handler } from "./fake-approval-cards-engine";
import { type CodeSessionMethods, codeSessionHandlers } from "./fake-code-sessions";

interface PresetSeed {
  id: string;
  name: string;
  command: string;
  args: string[];
  stateDirs: string[];
  description: string;
  installHint: string;
}

const PRESETS: readonly PresetSeed[] = [
  {
    id: "opencode",
    name: "OpenCode",
    command: "opencode",
    args: ["acp"],
    stateDirs: [],
    description: "Open-source terminal coding agent speaking native ACP.",
    installHint: "curl -fsSL https://opencode.ai/install | bash",
  },
  {
    id: "openhands",
    name: "OpenHands",
    command: "openhands",
    args: ["acp"],
    stateDirs: [".openhands"],
    description: "OpenHands SDK coding agent speaking native ACP.",
    installHint: "uv tool install openhands --python 3.12",
  },
  {
    id: "qwen",
    name: "Qwen Code",
    command: "qwen",
    args: ["--acp"],
    stateDirs: [".qwen"],
    description: "Qwen Code open-source coding CLI speaking native ACP.",
    installHint: "npm install -g @qwen-code/qwen-code",
  },
  {
    id: "hermes",
    name: "Hermes",
    command: "hermes",
    args: ["acp"],
    stateDirs: [".hermes"],
    description: "Nous Research Hermes coding agent speaking native ACP.",
    installHint: "curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash",
  },
  {
    id: "kimi",
    name: "Kimi CLI",
    command: "kimi",
    args: ["acp"],
    stateDirs: [".kimi"],
    description: "Kimi CLI coding agent speaking native ACP.",
    installHint: "uv tool install kimi-cli",
  },
  {
    id: "goose",
    name: "Goose",
    command: "goose",
    args: ["acp"],
    stateDirs: [".config/goose"],
    description: "Block's open-source Rust coding agent speaking native ACP.",
    installHint: "brew install block-goose-cli",
  },
  {
    id: "cline",
    name: "Cline",
    command: "cline",
    args: ["--acp"],
    stateDirs: [".cline"],
    description: "Open-source autonomous coding CLI speaking native ACP.",
    installHint: "npm install -g cline",
  },
];

const PRESET_BY_ID = new Map(PRESETS.map((preset) => [preset.id, preset]));

export class FakeCodingHarnesses {
  defaultAgent = "pi";
  defaultPlace: "mac" | "cloud_computer" = "mac";
  hasCloudComputer = false;
  computerConnected = true;
  computerName = "This computer";
  installedCommands = new Set<string>(["opencode", "openhands"]);
  custom: {
    id: string;
    name: string;
    command: string;
    args: string[];
    stateDirs: string[];
    model: string | null;
  }[] = [];

  view() {
    const installedOf = (command: string): boolean | null =>
      this.computerConnected ? this.installedCommands.has(command) : null;

    return {
      default_agent: this.defaultAgent,
      default_place: this.defaultPlace,
      has_cloud_computer: this.hasCloudComputer,
      computer_connected: this.computerConnected,
      computer_name: this.computerName,
      harnesses: [
        {
          id: "pi",
          slug: null,
          kind: "pi" as const,
          name: "Pi",
          summary:
            "Open-source Pi harness, installed automatically and routed through Atlas's model.",
          command: "pi",
          args: ["--mode", "rpc"],
          state_dirs: [".pi"],
          model: null,
          place: this.defaultPlace,
          installed: true,
          install_hint: null,
          builtin: true,
          removable: false,
        },
        {
          id: "atlas",
          slug: null,
          kind: "atlas" as const,
          name: "Atlas's coding agent",
          summary: "Built-in OpenCode harness routed through Atlas's configured AI model.",
          command: "opencode",
          args: [],
          state_dirs: [],
          model: null,
          place: this.hasCloudComputer ? ("cloud_computer" as const) : ("mac" as const),
          installed: true,
          install_hint: null,
          builtin: true,
          removable: false,
        },
        ...this.custom.map((each) => {
          const preset = PRESET_BY_ID.get(each.id);
          return {
            id: `acp:${each.id}`,
            slug: each.id,
            kind: "acp" as const,
            name: each.name,
            summary:
              preset?.description ??
              `Custom open-source ACP harness (${[each.command, ...each.args].join(" ")}).`,
            command: each.command,
            args: each.args,
            state_dirs: each.stateDirs,
            model: each.model,
            place: this.defaultPlace,
            installed: installedOf(each.command),
            install_hint: preset?.installHint ?? null,
            builtin: false,
            removable: true,
          };
        }),
      ],
      presets: PRESETS.map((preset) => ({
        id: preset.id,
        name: preset.name,
        command: preset.command,
        args: preset.args,
        state_dirs: preset.stateDirs,
        description: preset.description,
        install_hint: preset.installHint,
        installed: installedOf(preset.command),
      })),
    };
  }

  readonly handlers: {
    "coding_harness.read": Handler<"coding_harness.read">;
    "coding_harness.set_default": Handler<"coding_harness.set_default">;
    "coding_harness.save": Handler<"coding_harness.save">;
    "coding_harness.remove": Handler<"coding_harness.remove">;
  } & { [M in CodeSessionMethods]: Handler<M> } = {
    ...codeSessionHandlers,
    "coding_harness.read": (_params, { answer }) => answer(this.view()),
    "coding_harness.set_default": (params, { answer }) => {
      this.defaultAgent = params.agent;
      if (params.place) this.defaultPlace = params.place;
      answer(this.view());
    },
    "coding_harness.save": (params, { answer }) => {
      const slug = params.id.replace(/^acp:/, "");
      const entry = {
        id: slug,
        name: params.name,
        command: params.command,
        args: params.args ?? [],
        stateDirs: params.state_dirs ?? [],
        model: params.model ?? null,
      };
      const idx = this.custom.findIndex((each) => each.id === slug);
      if (idx >= 0) this.custom[idx] = entry;
      else this.custom.push(entry);
      answer(this.view());
    },
    "coding_harness.remove": (params, { answer }) => {
      const slug = params.id.replace(/^acp:/, "");
      this.custom = this.custom.filter((each) => each.id !== slug);
      if (this.defaultAgent === `acp:${slug}`) {
        this.defaultAgent = "pi";
      }
      answer(this.view());
    },
  };
}
