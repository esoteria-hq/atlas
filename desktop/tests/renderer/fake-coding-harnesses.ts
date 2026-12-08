// Stateful coding harness RPC mock for renderer Settings tests (`coding_harness.*`).
import type { Handler } from "./fake-approval-cards-engine";

export class FakeCodingHarnesses {
  defaultAgent = "atlas";
  defaultPlace: "mac" | "cloud_computer" = "mac";
  hasCloudComputer = false;
  computerConnected = true;
  computerName = "This computer";
  custom: {
    id: string;
    name: string;
    command: string;
    args: string[];
    stateDirs: string[];
    model: string | null;
    installed: boolean | null;
  }[] = [];

  view() {
    return {
      default_agent: this.defaultAgent,
      default_place: this.defaultPlace,
      has_cloud_computer: this.hasCloudComputer,
      computer_connected: this.computerConnected,
      computer_name: this.computerName,
      harnesses: [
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
          builtin: true,
          removable: false,
        },
        {
          id: "pi",
          slug: null,
          kind: "pi" as const,
          name: "Pi",
          summary: "Open-source Pi coding harness (`pi --mode rpc`) with isolated ~/.pi state.",
          command: "pi",
          args: ["--mode", "rpc"],
          state_dirs: [".pi"],
          model: null,
          place: null,
          installed: false,
          builtin: true,
          removable: false,
        },
        ...this.custom.map((each) => ({
          id: `acp:${each.id}`,
          slug: each.id,
          kind: "acp" as const,
          name: each.name,
          summary: `Custom open-source ACP harness (\`${[each.command, ...each.args].join(" ")}\`).`,
          command: each.command,
          args: each.args,
          state_dirs: each.stateDirs,
          model: each.model,
          place: null,
          installed: each.installed,
          builtin: false,
          removable: true,
        })),
      ],
      presets: [
        {
          id: "goose",
          name: "Goose",
          command: "goose",
          args: ["acp"],
          state_dirs: [".config/goose"],
          description: "Open-source Rust coding agent by Block speaking native ACP (`goose acp`).",
        },
        {
          id: "cline",
          name: "Cline",
          command: "cline",
          args: ["--acp"],
          state_dirs: [".cline"],
          description: "Open-source autonomous coding agent speaking ACP (`cline --acp`).",
        },
      ],
    };
  }

  readonly handlers: {
    "coding_harness.read": Handler<"coding_harness.read">;
    "coding_harness.set_default": Handler<"coding_harness.set_default">;
    "coding_harness.save": Handler<"coding_harness.save">;
    "coding_harness.remove": Handler<"coding_harness.remove">;
  } = {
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
        installed: true,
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
        this.defaultAgent = "atlas";
      }
      answer(this.view());
    },
  };
}
