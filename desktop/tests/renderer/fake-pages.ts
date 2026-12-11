// The fake engine's methods about what a chat shows and shares, over the engine's fields.
import type { ShareView } from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

type PageMethod =
  | "canvas.allow_live"
  | "canvas.feedback"
  | "canvas.get"
  | "canvas.image"
  | "canvas.refresh"
  | "doc.get"
  | "doc.save"
  | "mac_execution.list"
  | "mac_execution.set"
  | "mcp_app.call_tool"
  | "mcp_app.list"
  | "share.create"
  | "share.list"
  | "share.revoke";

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
    "canvas.get": ({ file_id }, { answer }) => {
      const of = engine.canvasFiles.get(file_id);
      const found = engine.canvases.find((c) => c.file_id === file_id || c.canvas_id === of);
      answer({ canvas: found ?? null });
    },
    "doc.get": ({ file_id }, { answer }) => answer({ doc: engine.docs.get(file_id) ?? null }),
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
