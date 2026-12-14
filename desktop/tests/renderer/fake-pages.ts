// The fake engine's methods about what a chat shows and shares, over the engine's fields.
import type {
  CanvasView,
  DocView,
  ShareView,
  VersionDiffLine,
  VersionDiffResult,
} from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

type PageMethod =
  | "canvas.allow_live"
  | "canvas.diff"
  | "canvas.feedback"
  | "canvas.get"
  | "canvas.image"
  | "canvas.refresh"
  | "canvas.versions"
  | "doc.diff"
  | "doc.get"
  | "doc.save"
  | "doc.versions"
  | "mac_execution.list"
  | "mac_execution.set"
  | "mcp_app.call_tool"
  | "mcp_app.list"
  | "share.create"
  | "share.list"
  | "share.revoke";

function docVersionsOf(engine: FakeEngine, fileId: string): DocView[] {
  const held = engine.docs.get(fileId);
  if (!held) return [];
  const byVersion = new Map<number, DocView>();
  for (const entry of engine.docHistory.get(held.doc_id) ?? []) byVersion.set(entry.version, entry);
  byVersion.set(held.version, held);
  return [...byVersion.values()].sort((a, b) => a.version - b.version);
}

function canvasVersionsOf(engine: FakeEngine, fileId: string): CanvasView[] {
  const of = engine.canvasFiles.get(fileId);
  const found = engine.canvases.find((c) => c.file_id === fileId || c.canvas_id === of);
  const canvasId = found?.canvas_id ?? of;
  if (!canvasId) return [];
  const byVersion = new Map<number, CanvasView>();
  for (const entry of engine.canvasHistory.get(canvasId) ?? []) byVersion.set(entry.version, entry);
  for (const entry of engine.canvases) {
    if (entry.canvas_id === canvasId) byVersion.set(entry.version, entry);
  }
  return [...byVersion.values()].sort((a, b) => a.version - b.version);
}

function simpleLineDiff(
  before: string,
  after: string,
  fromVersion: number,
  toVersion: number,
): VersionDiffResult {
  const oldLines = before.split("\n");
  const newLines = after.split("\n");
  if (before === after) {
    return {
      from_version: fromVersion,
      to_version: toVersion,
      added: 0,
      removed: 0,
      lines: [],
      truncated: false,
    };
  }
  const lines: VersionDiffLine[] = [
    { kind: "hunk", text: `@@ -1,${oldLines.length} +1,${newLines.length} @@` },
  ];
  let added = 0;
  let removed = 0;
  const max = Math.max(oldLines.length, newLines.length);
  for (let i = 0; i < max; i += 1) {
    const a = oldLines[i];
    const b = newLines[i];
    if (a === b) {
      if (a !== undefined) lines.push({ kind: "context", text: a });
      continue;
    }
    if (a !== undefined) {
      lines.push({ kind: "remove", text: a });
      removed += 1;
    }
    if (b !== undefined) {
      lines.push({ kind: "add", text: b });
      added += 1;
    }
  }
  return {
    from_version: fromVersion,
    to_version: toVersion,
    added,
    removed,
    lines,
    truncated: false,
  };
}

export function pageHandlers(engine: FakeEngine): Pick<FakeEngine["handlers"], PageMethod> {
  return {
    "mcp_app.list": ({ session_id }, { answer }) => {
      const cards = engine.mcpApps.filter((card) => card.session_id === session_id);
      answer({
        cards,
        pages: engine.mcpAppPages.filter((page) => cards.some((card) => card.page_id === page.id)),
      });
    },
    "mcp_app.call_tool": (params, { answer, refuse }) => {
      engine.mcpAppCalls.push(params);
      const said = engine.mcpAppAnswer;
      if ("refused" in said) refuse({ code: -32602, message: said.refused });
      else answer({ result: said.result });
    },
    "share.list": ({ file_id }, { answer }) =>
      answer({
        shares: engine.shares.filter((share) => share.file_id === file_id).map(({ view }) => view),
        reachable: true,
      }),
    "share.create": ({ file_id, people = [], expires_in_days }, { answer }) => {
      const at = 1_791_700_000 + engine.shares.length;
      const view: ShareView = {
        id: `share-${engine.shares.length + 1}`,
        kind: people.length ? "people" : "link",
        people,
        url: `https://atlas.esoteria.ai/shared/rep.${String(engine.shares.length + 1).padStart(64, "a")}`,
        created_at: at,
        expires_at: expires_in_days ? at + expires_in_days * 86_400 : null,
      };
      engine.shares.unshift({ file_id, view });
      answer({ share: view });
    },
    "share.revoke": ({ id }, { answer }) => {
      const before = engine.shares.length;
      engine.shares = engine.shares.filter((share) => share.view.id !== id);
      answer({ revoked: engine.shares.length < before });
    },
    "canvas.get": ({ file_id, version }, { answer }) => {
      if (version != null) {
        const match = canvasVersionsOf(engine, file_id).find((c) => c.version === version);
        return answer({ canvas: match ?? null });
      }
      const of = engine.canvasFiles.get(file_id);
      const found = engine.canvases.find((c) => c.file_id === file_id || c.canvas_id === of);
      answer({ canvas: found ?? null });
    },
    "canvas.versions": ({ file_id }, { answer }) => {
      const list = canvasVersionsOf(engine, file_id);
      const first = list[0];
      answer({
        canvas_id: first ? first.canvas_id : null,
        versions: list.map(({ version, file_id: fid, updated_at }) => ({
          version,
          file_id: fid,
          updated_at,
        })),
      });
    },
    "canvas.diff": ({ file_id, from_version, to_version }, { answer }) => {
      const list = canvasVersionsOf(engine, file_id);
      const from = list.find((c) => c.version === from_version);
      const to = list.find((c) => c.version === to_version);
      answer({
        diff: from && to ? simpleLineDiff(from.module, to.module, from_version, to_version) : null,
      });
    },
    "doc.get": ({ file_id, version }, { answer }) => {
      if (version != null) {
        const match = docVersionsOf(engine, file_id).find((d) => d.version === version);
        return answer({ doc: match ?? null });
      }
      answer({ doc: engine.docs.get(file_id) ?? null });
    },
    "doc.versions": ({ file_id }, { answer }) => {
      const list = docVersionsOf(engine, file_id);
      const first = list[0];
      answer({
        doc_id: first ? first.doc_id : null,
        versions: list.map(({ version, by, updated_at }) => ({ version, by, updated_at })),
      });
    },
    "doc.diff": ({ file_id, from_version, to_version }, { answer }) => {
      const list = docVersionsOf(engine, file_id);
      const from = list.find((d) => d.version === from_version);
      const to = list.find((d) => d.version === to_version);
      answer({
        diff: from && to ? simpleLineDiff(from.body, to.body, from_version, to_version) : null,
      });
    },
    "doc.save": ({ file_id, body, version }, { answer }) => {
      const held = engine.docs.get(file_id);
      if (!held) return answer({ doc: null, refused: "This Doc isn't kept any more." });
      if (held.version !== version)
        return answer({
          doc: held,
          refused:
            "Atlas changed this Doc while you were editing. Your words are still in the box.",
        });
      engine.docSaves.push({ file_id, version, body });
      const saved = { ...held, version: held.version + 1, body, by: "user" as const };
      const existing = docVersionsOf(engine, file_id);
      engine.docHistory.set(held.doc_id, [...existing, saved]);
      engine.docs.set(file_id, saved);
      answer({ doc: saved, refused: null });
    },
    "canvas.image": ({ canvas_id, name }, { answer }) => {
      const held = engine.canvasImages.get(`${canvas_id}/${name}`);
      answer(held ?? { media_type: null, data: null });
    },
    "canvas.refresh": ({ file_id }, { answer }) => {
      const found = engine.canvases.find((c) => c.file_id === file_id);
      answer(engine.canvasRefresh?.() ?? { sources: found?.sources ?? [], refreshed_at: null });
    },
    "canvas.allow_live": ({ file_id }, { answer }) => {
      const found = engine.canvases.find((c) => c.file_id === file_id);
      if (found) found.live_consent = "allowed";
      answer(engine.canvasRefresh?.() ?? { sources: found?.sources ?? [], refreshed_at: null });
    },
    "canvas.feedback": ({ file_id, rating }, { answer }) => {
      const of = engine.canvasFiles.get(file_id);
      const found = engine.canvases.find((c) => c.file_id === file_id || c.canvas_id === of);
      if (!found) return answer({ feedback: null });
      found.feedback = rating;
      answer({ feedback: rating });
    },
    "mac_execution.list": (_, { answer }) => answer({ computers: engine.computers }),
    "mac_execution.set": ({ device_id, mode }, { answer, refuse }) => {
      const found = engine.computers.find((each) => each.device_id === device_id);
      if (!found) return refuse({ code: -32602, message: "No such computer." });
      found.mode = mode;
      answer(found);
    },
  };
}
