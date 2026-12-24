// Product skills behind the typed renderer engine boundary.
import type { RpcMethods, SkillReadResult, SkillRevisionView } from "../../src/contract/generated";

type Method =
  | "skill.list"
  | "skill.read"
  | "skill.file_read"
  | "skill.file_write"
  | "skill.file_delete"
  | "skill.history"
  | "skill.rollback"
  | "skill.enable"
  | "skill.import"
  | "skill.remove";

type Handlers = {
  [M in Method]: (
    params: RpcMethods[M]["params"],
    exchange: {
      answer(result: RpcMethods[M]["result"]): void;
      refuse(error: { code: number; message: string }): void;
    },
  ) => void;
};

export interface FakeSkillFile {
  content: string | null;
  editable: boolean;
  sizeBytes: number;
  sha256: string;
}

interface StoredRevision {
  view: SkillRevisionView;
  before: Record<string, FakeSkillFile> | null;
}

function fakeSha(text: string): string {
  let hash = 2166136261;
  for (let i = 0; i < text.length; i += 1) {
    hash ^= text.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return (hash >>> 0).toString(16).padStart(8, "0").repeat(8);
}

function cloneFiles(files: Record<string, FakeSkillFile>): Record<string, FakeSkillFile> {
  return Object.fromEntries(Object.entries(files).map(([k, v]) => [k, { ...v }]));
}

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
    file_count: null,
    content: "",
    files: [],
    ...extra,
  };
}

export class FakeSkills {
  entries: SkillReadResult[] = [];
  fileContents = new Map<string, Record<string, FakeSkillFile>>();
  revisions = new Map<string, StoredRevision[]>();
  nextRev = 1;

  private ensureFolder(entry: SkillReadResult): Record<string, FakeSkillFile> {
    let folder = this.fileContents.get(entry.id);
    if (!folder) {
      const content = entry.content || "";
      folder = {
        "SKILL.md": {
          content,
          editable: true,
          sizeBytes: content.length,
          sha256: fakeSha(content),
        },
      };
      this.fileContents.set(entry.id, folder);
    }
    return folder;
  }

  setSkillFiles(id: string, files: Record<string, FakeSkillFile>): void {
    this.fileContents.set(id, cloneFiles(files));
    const entry = this.entries.find((s) => s.id === id);
    if (entry) {
      entry.files = Object.keys(files).sort();
      entry.file_count = entry.files.length;
      if (files["SKILL.md"]?.content != null) entry.content = files["SKILL.md"].content;
    }
  }

  readonly handlers: Handlers = {
    "skill.list": (_params, { answer }) => {
      const bare = this.entries.find((skill) => !skill.id.includes(":"));
      if (bare) throw new Error(`skill ${bare.id}: the engine's ids are <origin>:<path>`);
      answer({
        skills: this.entries.map((skill) => {
          const folder = this.fileContents.get(skill.id);
          return {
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
              (skill.origin === "personal"
                ? "personal"
                : skill.connector
                  ? "connector"
                  : "builtin"),
            category: skill.category ?? null,
            file_count:
              skill.origin === "personal"
                ? folder
                  ? Object.keys(folder).length
                  : (skill.file_count ?? 1)
                : null,
          };
        }),
      });
    },
    "skill.read": ({ id }, { answer, refuse }) => {
      const entry = this.entries.find((s) => s.id === id);
      if (entry) answer(entry);
      else refuse({ code: -32602, message: "No such skill." });
    },
    "skill.file_read": ({ id, file_path }, { answer, refuse }) => {
      const entry = this.entries.find((s) => s.id === id);
      if (!entry) return refuse({ code: -32602, message: "No such skill." });
      const folder = this.ensureFolder(entry);
      const target = file_path || "SKILL.md";
      const file = folder[target];
      if (!file)
        return refuse({ code: -32602, message: "Choose a member inside this skill package." });
      const entries = Object.entries(folder)
        .sort(([a], [b]) => a.localeCompare(b))
        .map(([path, f]) => ({ path, size_bytes: f.sizeBytes, editable: f.editable }));
      answer({
        id: entry.id,
        name: entry.name,
        origin: entry.origin,
        version: entry.version,
        file_path: target,
        editable: file.editable,
        content: file.content,
        sha256: file.sha256,
        size_bytes: file.sizeBytes,
        files: entries,
        total_bytes: entries.reduce((acc, f) => acc + f.size_bytes, 0),
        max_file_bytes: 512 * 1024,
        max_package_bytes: 8 * 1024 * 1024,
      });
    },
    "skill.file_write": (
      { id, file_path, content, content_base64, opened_sha256, summary },
      { answer },
    ) => {
      const entry = this.entries.find((s) => s.id === id);
      if (!entry || entry.origin !== "personal") {
        return answer({
          outcome: {
            status: "refused",
            id,
            file_path,
            reason: "Only personal skills can be edited.",
          },
        });
      }
      const folder = this.ensureFolder(entry);
      const existing = folder[file_path];
      if (existing) {
        if (!opened_sha256 || opened_sha256 !== existing.sha256) {
          return answer({
            outcome: {
              status: "stale",
              id,
              file_path,
              sha256: existing.sha256,
              reason: "This file changed while you had it open.",
            },
          });
        }
      } else if (opened_sha256) {
        return answer({
          outcome: {
            status: "stale",
            id,
            file_path,
            reason: "This file was removed while you had it open.",
          },
        });
      }
      const before = cloneFiles(folder);
      const editable = content !== undefined && content !== null;
      const rawText = editable ? content : (content_base64 ?? "");
      const sha = fakeSha(`${file_path}:${rawText}`);
      folder[file_path] = {
        content: editable ? content : null,
        editable,
        sizeBytes: rawText.length,
        sha256: sha,
      };
      this.setSkillFiles(id, folder);
      const revId = `rev-${Date.now()}-${String(this.nextRev++).padStart(8, "0")}`;
      const list = this.revisions.get(id) ?? [];
      list.unshift({
        view: {
          id: revId,
          at_ms: Date.now(),
          line: summary || (existing ? `Updated ${file_path}` : `Added ${file_path}`),
          paths: [file_path],
          diff: [existing ? `+ Updated ${file_path}` : `+ Added ${file_path}`],
          restorable: true,
        },
        before,
      });
      this.revisions.set(id, list);
      answer({
        outcome: {
          status: "saved",
          id,
          file_path,
          sha256: sha,
          version: sha.slice(0, 8),
          revision_id: revId,
        },
      });
    },
    "skill.file_delete": ({ id, file_path, opened_sha256, summary }, { answer }) => {
      const entry = this.entries.find((s) => s.id === id);
      if (!entry || entry.origin !== "personal") {
        return answer({
          outcome: {
            status: "refused",
            id,
            file_path,
            reason: "Only personal skills can be edited.",
          },
        });
      }
      if (file_path === "SKILL.md") {
        return answer({
          outcome: { status: "refused", id, file_path, reason: "SKILL.md cannot be removed." },
        });
      }
      const folder = this.ensureFolder(entry);
      const existing = folder[file_path];
      if (!existing) {
        return answer({
          outcome: { status: "stale", id, file_path, reason: "This file was already removed." },
        });
      }
      if (opened_sha256 && opened_sha256 !== existing.sha256) {
        return answer({
          outcome: {
            status: "stale",
            id,
            file_path,
            sha256: existing.sha256,
            reason: "This file changed while you had it open.",
          },
        });
      }
      const before = cloneFiles(folder);
      const remaining = Object.fromEntries(Object.entries(folder).filter(([k]) => k !== file_path));
      this.setSkillFiles(id, remaining);
      const revId = `rev-${Date.now()}-${String(this.nextRev++).padStart(8, "0")}`;
      const list = this.revisions.get(id) ?? [];
      list.unshift({
        view: {
          id: revId,
          at_ms: Date.now(),
          line: summary || `Removed ${file_path}`,
          paths: [file_path],
          diff: [`- Removed ${file_path}`],
          restorable: true,
        },
        before,
      });
      this.revisions.set(id, list);
      answer({ outcome: { status: "saved", id, file_path, version: revId, revision_id: revId } });
    },
    "skill.history": ({ id }, { answer }) => {
      const list = this.revisions.get(id) ?? [];
      answer({ id, revisions: list.map((r) => r.view) });
    },
    "skill.rollback": ({ id, revision_id }, { answer, refuse }) => {
      const list = this.revisions.get(id) ?? [];
      const target = list.find((r) => r.view.id === revision_id);
      if (!target || !target.before) {
        return refuse({ code: -32602, message: "No such revision." });
      }
      const entry = this.entries.find((s) => s.id === id);
      if (!entry) return refuse({ code: -32602, message: "No such skill." });
      const before = cloneFiles(this.ensureFolder(entry));
      this.setSkillFiles(id, target.before);
      const revId = `rev-${Date.now()}-${String(this.nextRev++).padStart(8, "0")}`;
      list.unshift({
        view: {
          id: revId,
          at_ms: Date.now(),
          line: `Rolled back before: ${target.view.line}`,
          paths: target.view.paths,
          diff: target.view.paths.map((p) => `Restored ${p}`),
          restorable: true,
        },
        before,
      });
      answer({ id, version: revId, revision_id: revId, restored_paths: target.view.paths });
    },
    "skill.enable": ({ id, enabled }, { answer }) => {
      const entry = this.entries.find((s) => s.id === id);
      if (entry) entry.enabled = enabled;
      answer({ id });
    },
    "skill.remove": ({ id }, { answer }) => {
      this.entries = this.entries.filter((s) => s.id !== id);
      this.fileContents.delete(id);
      this.revisions.delete(id);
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
        file_count: Object.keys(files).length,
        content,
        files: Object.keys(files),
      });
      const stored: Record<string, FakeSkillFile> = {};
      for (const [k, b64] of Object.entries(files)) {
        const text = atob(b64);
        stored[k] = {
          content: text,
          editable: true,
          sizeBytes: text.length,
          sha256: fakeSha(text),
        };
      }
      this.fileContents.set(id, stored);
      answer({ id });
    },
  };
}
