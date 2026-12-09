// Published files as the engine keeps them: metadata, bounded bytes, and a Drive file as it is now.
import { answerOf } from "../../shared/engine-client";
import type { EngineClient } from "../../shared/engine-client";
import { queryOptions } from "@tanstack/react-query";
import type { ArtifactView } from "../../contract/generated";
import { kept } from "./page-copy";
import type { AtlasSources } from "./sources";
import type { Downloaded, OpenFile } from "./files";
import { sessionFileOf } from "./session-files";

/** The chat a file belongs to: for a Subagent's file, the chat that started the Subagent. Make's
 * Change and Open the chat go there, and a Canvas's reply. */
export const chatOf = (file: Pick<ArtifactView, "session_id" | "root_session_id">): string =>
  file.root_session_id ?? file.session_id;

export const openFile = (file: ArtifactView): OpenFile => ({
  id: file.id,
  name: file.name,
  kind: file.kind,
  at: new Date(file.created_at * 1000).toISOString(),
  meta: {
    bytes: file.size,
    mediaType: file.media_type,
    retained: true,
    ...(file.verification !== undefined ? { verification: file.verification } : {}),
  },
  madeBy: { askSession: chatOf(file) },
  drive: file.drive_file
    ? { file: file.drive_file, removed: file.drive_problem === "removed" }
    : null,
});

const decoded = (data: string) => Uint8Array.from(atob(data), (c) => c.charCodeAt(0));

export type PublishedFileKeys =
  | "file"
  | "fileBytes"
  | "fileDownload"
  | "filePdf"
  | "fileText"
  | "fileSheets"
  | "deleteFile"
  | "canvas"
  | "refreshCanvas"
  | "canvasImage"
  | "doc"
  | "saveDoc"
  | "shares"
  | "share"
  | "revokeShare"
  | "saveFileToDrive"
  | "sessionFiles";

/** The files group as the engine keeps them, before the Mac, sent and card routes
 * (`engine-sources.ts`) lay their ids over it. */
export function publishedFileSources(engine: EngineClient): Pick<AtlasSources, PublishedFileKeys> {
  const download = async (id: string): Promise<Downloaded> => {
    let chunk = await engine.request("artifact.read", { id, offset: 0 });
    const { size, digest, name, drive_state: drive } = chunk;
    const output = new Uint8Array(size);
    let offset = 0;
    while (true) {
      const data = decoded(chunk.data);
      if (
        chunk.digest !== digest ||
        chunk.size !== size ||
        chunk.next_offset !== offset + data.length ||
        (data.length === 0 && !chunk.eof) ||
        chunk.next_offset > size
      )
        throw new Error("This file changed while downloading.");
      output.set(data, offset);
      offset = chunk.next_offset;
      if (chunk.eof !== (offset === size)) throw new Error("Incomplete download.");
      if (chunk.eof)
        return {
          bytes: output,
          ...(name !== undefined ? { name } : {}),
          ...(drive !== undefined ? { drive } : {}),
        };
      chunk = await engine.request("artifact.read", { id, offset });
    }
  };
  const bytes = async (id: string) => (await download(id)).bytes;
  return {
    file: async (id) => {
      const { file } = await engine.request("artifact.get", { id });
      return file ? openFile(file) : null;
    },
    fileBytes: bytes,
    canvas: async (fileId) => (await engine.request("canvas.get", { file_id: fileId })).canvas,
    refreshCanvas: (fileId) => engine.request("canvas.refresh", { file_id: fileId }),
    canvasImage: (canvasId, name) => engine.request("canvas.image", { canvas_id: canvasId, name }),
    doc: async (fileId) => (await engine.request("doc.get", { file_id: fileId })).doc,
    saveDoc: (fileId, body, version) =>
      engine.once("doc.save", { file_id: fileId, body, version }).then(answerOf),
    shares: (fileId) => engine.request("share.list", { file_id: fileId }),
    share: async (fileId, how) =>
      (
        await engine
          .once("share.create", {
            file_id: fileId,
            ...("people" in how ? { people: how.people } : { expires_in_days: how.days }),
          })
          .then(answerOf)
      ).share,
    revokeShare: async (id) => {
      await engine.once("share.revoke", { id });
    },
    fileDownload: download,
    fileText: async (id) => {
      const { content, truncated } = await engine.request("artifact.text", { id });
      return { text: content, truncated };
    },
    fileSheets: async (id) => {
      const read = await engine.request("artifact.sheets", { id });
      return {
        sheets: read.sheets,
        ...(read.drive_state !== undefined ? { drive: read.drive_state } : {}),
      };
    },
    deleteFile: async (id) => {
      await engine.once("artifact.delete", { id });
    },
    saveFileToDrive: async (id) => {
      const { place, refused } = await engine.once("artifact.save_to_drive", { id }).then(answerOf);
      if (!place) throw new Error(refused ?? "place_failed");
      return place;
    },
    filePdf: async (id) => {
      const { file } = await engine.request("artifact.get", { id });
      if (file?.kind === "pdf") return { pdf: await bytes(id) };
      const first = await engine.request("artifact.preview", { id });
      const result = new Uint8Array(first.size);
      let chunk = first;
      let offset = 0;
      while (true) {
        const data = decoded(chunk.data);
        if (
          chunk.digest !== first.digest ||
          chunk.next_offset !== offset + data.length ||
          !data.length
        )
          throw new Error("This preview changed while downloading.");
        result.set(data, offset);
        offset = chunk.next_offset;
        if (chunk.eof) break;
        chunk = await engine.request("artifact.preview", { id, offset });
      }
      if (offset !== result.length) throw new Error("Incomplete preview.");
      return {
        pdf: result,
        ...(first.drive_state !== undefined ? { drive: first.drive_state } : {}),
      };
    },
    sessionFiles: async (session_id) => {
      const read = await engine.request("artifact.list", { session_id });
      return {
        files: read.files.map(sessionFileOf),
        homeProjects: new Set(read.home_projects ?? []),
      };
    },
  };
}

/** Every file Atlas published, across chats, and how full its file space is: Make's gallery. */
export interface AllPublished {
  files: ArtifactView[];
  usedBytes: number;
  limitBytes: number;
  /** The engine says the space is nearly full. */
  warning: boolean;
}

export const ALL_PUBLISHED_KEY = ["published-files", "all"] as const;

export async function allPublished(engine: EngineClient): Promise<AllPublished> {
  const read = await engine.request("artifact.list", {});
  return {
    files: read.files,
    usedBytes: read.used_bytes,
    limitBytes: read.limit_bytes,
    warning: read.warning,
  };
}

/** The gallery's read, kept by the page copy so Make opens with what it last showed. */
export const allPublishedQuery = (engine: EngineClient) =>
  queryOptions({ queryKey: ALL_PUBLISHED_KEY, queryFn: () => allPublished(engine), ...kept });
