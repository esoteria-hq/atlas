// Product skills behind the typed renderer engine boundary.
import type { RpcMethods, SkillReadResult } from "../../src/contract/generated";
type Method = "skill.list" | "skill.read" | "skill.enable" | "skill.import" | "skill.remove";
type Handlers = {
  [M in Method]: (
    params: RpcMethods[M]["params"],
    exchange: {
      answer(result: RpcMethods[M]["result"]): void;
      refuse(error: { code: number; message: string }): void;
    },
  ) => void;
};
/** A skill as the engine lists it: its id is `<origin>:<path>` (atlas/skills/catalog.py), its
 * name the package's front matter `name`. The desktop matches starters by name. */
export function engineSkill(name: string, extra: Partial<SkillReadResult> = {}): SkillReadResult {
  return {
    id: `bundled:${name}`,
    name,
    description: "",
    origin: "bundled",
    version: "1",
    enabled: true,
    problem: null,
    connector: null,
    kind: "builtin",
    category: null,
    content: "",
    files: [],
    ...extra,
  };
}

export class FakeSkills {
  entries: SkillReadResult[] = [];
  readonly handlers: Handlers = {
    "skill.list": (_params, { answer }) => {
      const bare = this.entries.find((skill) => !skill.id.includes(":"));
      if (bare) throw new Error(`skill ${bare.id}: the engine's ids are <origin>:<path>`);
      answer({
        skills: this.entries.map((skill) => ({
          id: skill.id,
          name: skill.name,
          description: skill.description,
          origin: skill.origin,
          version: skill.version,
          enabled: skill.enabled,
          problem: skill.problem,
          connector: skill.connector ?? null,
          kind:
            skill.kind ??
            (skill.origin === "personal" ? "personal" : skill.connector ? "connector" : "builtin"),
          category: skill.category ?? null,
        })),
      });
    },
    "skill.read": ({ id }, { answer, refuse }) => {
      const entry = this.entries.find((s) => s.id === id);
      if (entry) answer(entry);
      else refuse({ code: -32602, message: "No such skill." });
    },
    "skill.enable": ({ id, enabled }, { answer }) => {
      const entry = this.entries.find((s) => s.id === id);
      if (entry) entry.enabled = enabled;
      answer({ id });
    },
    "skill.remove": ({ id }, { answer }) => {
      this.entries = this.entries.filter((s) => s.id !== id);
      answer({ id });
    },
    "skill.import": ({ files, expected_version }, { answer, refuse }) => {
      const content = atob(files["SKILL.md"] ?? "");
      const name = /^name: (.+)$/m.exec(content)?.[1];
      const description = /^description: (.+)$/m.exec(content)?.[1];
      if (!name || !description) return refuse({ code: -32602, message: "Invalid skill." });
      const id = "personal:" + name;
      const existing = this.entries.find((s) => s.id === id);
      if (existing && expected_version !== existing.version)
        return refuse({ code: -32602, message: "Inspect the skill version before replacing it." });
      this.entries = this.entries.filter((s) => s.id !== id);
      this.entries.push({
        id,
        name,
        description,
        origin: "personal",
        version: "imported",
        enabled: true,
        problem: null,
        kind: "personal",
        category: null,
        content,
        files: Object.keys(files),
      });
      answer({ id });
    },
  };
}
