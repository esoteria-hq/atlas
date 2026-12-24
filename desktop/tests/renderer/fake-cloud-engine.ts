// The fake cloud engine: retained results, GitHub scope and how the cloud computer's asks ended.
import {
  RPC_ERROR_CODES,
  type ArtifactDriveResult,
  type BrowserPlace,
  type ArtifactView,
  type ComputerUpdatePayload,
  type DriveState,
  type GitHubPrPreview,
  type LinkTitle,
  type ScreenEnding,
  type SheetView,
} from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

export class FakeCloudEngine {
  readonly publishedFiles = new Map<string, ArtifactView>();
  /** Folders old Projects moved to at the home folder's top, as the cloud computer named them. */
  readonly homeProjects: string[] = [];
  readonly publishedBytes = new Map<string, Uint8Array>();
  /** Published files whose words `artifact.text` answers cut short (its bytes are what it keeps). */
  readonly publishedCut = new Set<string>();
  /** Published files whose pages `artifact.preview` says once are still being drawn. */
  readonly stillDrawing = new Set<string>();
  /** A published spreadsheet's sheets, as `artifact.sheets` reads them; a file without is refused. */
  readonly publishedSheets = new Map<string, SheetView[]>();
  /** How each Drive file's reads went (`drive_state`): none for a file with no Drive file. */
  readonly driveStates = new Map<string, DriveState>();
  /** The name a Drive file's Download saves as (its export's), when not the published file's. */
  readonly downloadNames = new Map<string, string>();
  githubSelected: number[] = [];
  /** Resolved titles returned by `links.titles`, keyed by URL. */
  readonly linkTitles = new Map<string, LinkTitle>();
  /** Resolved PR previews returned by `github.pr_preview`, keyed by `owner/repo#number`. */
  readonly prPreviews = new Map<string, GitHubPrPreview>();
  /** What Save to Drive answers (a connected Drive by default), and the files it was asked for. */
  driveAnswer: ArtifactDriveResult = {
    place: { provider: "google", url: "https://drive.google.com/file/d/saved/view" },
    refused: null,
  };
  readonly savedToDrive: string[] = [];
  /** How each ask handed back with its key ended, by the chat that shows it, as the engine keeps
   * them (a later hand back of the same ask replaces it). */
  readonly screenEndings = new Map<string, Map<string, ScreenEnding["ending"]>>();
  keepEnding(sessionId: string, ask: string, ending: ScreenEnding["ending"]): void {
    const kept = this.screenEndings.get(sessionId) ?? new Map<string, ScreenEnding["ending"]>();
    this.screenEndings.set(sessionId, kept.set(ask, ending));
  }
  /** The cloud computer's update each chat was last told, as the engine keeps it
   * (`SessionUpdates.told`); `screen.endings` and `screen.state` answer it without its page or
   * task. */
  readonly computerTold = new Map<string, ComputerUpdatePayload>();
  browser: BrowserPlace | undefined = undefined;
  /** `payload` as the engine sends it to `sessionId`, naming Atlas's Chrome when it browses there,
   * kept as what that chat was last told. */
  sent(sessionId: string, payload: ComputerUpdatePayload): ComputerUpdatePayload {
    const named = this.browser === "atlas_chrome" ? { browser: this.browser, ...payload } : payload;
    this.computerTold.set(sessionId, named);
    return named;
  }
  readonly handlers: Pick<
    FakeEngine["handlers"],
    | "screen.endings"
    | "links.titles"
    | "artifact.list"
    | "artifact.text"
    | "artifact.get"
    | "artifact.read"
    | "artifact.picture_draft"
    | "artifact.picture_parts"
    | "artifact.preview"
    | "artifact.sheets"
    | "artifact.delete"
    | "artifact.publish"
    | "artifact.save_to_drive"
    | "github.repositories"
    | "github.select"
    | "github.pr_preview"
  > = {
    "screen.endings": ({ session_id }, { answer }) =>
      answer({
        endings: [...(this.screenEndings.get(session_id) ?? [])].map(([ask, ending]) => ({
          ask,
          ending,
        })),
        computer: told(this.computerTold.get(session_id)),
      }),
    "artifact.list": ({ session_id, reply_id }, { answer }) =>
      answer({
        files: [...this.publishedFiles.values()].filter(
          (f) =>
            (!session_id || f.session_id === session_id) &&
            (reply_id == null || f.reply_id === reply_id),
        ),
        used_bytes: [...this.publishedFiles.values()].reduce((total, f) => total + f.size, 0),
        limit_bytes: 2147483648,
        warning: false,
        home_projects: this.homeProjects,
      }),
    "artifact.text": ({ id }, { answer }) =>
      answer({
        content: new TextDecoder().decode(this.publishedBytes.get(id)),
        truncated: this.publishedCut.has(id),
      }),
    "artifact.get": ({ id }, { answer }) => answer({ file: this.publishedFiles.get(id) ?? null }),
    "artifact.read": ({ id, offset = 0, limit = 1048576 }, { answer, refuse }) => {
      const file = this.publishedFiles.get(id),
        bytes = this.publishedBytes.get(id);
      if (!file || !bytes)
        return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: "File missing." });
      const chunk = bytes.slice(offset, offset + limit);
      answer({
        data: btoa(Array.from(chunk, (byte) => String.fromCharCode(byte)).join("")),
        next_offset: offset + chunk.length,
        eof: offset + chunk.length >= bytes.length,
        digest: file.digest,
        size: bytes.length,
        drive_state: this.driveStates.get(id) ?? null,
        name: this.downloadNames.get(id) ?? file.name,
      });
    },
    "artifact.picture_draft": (_params, { answer }) => answer({ draft: null }),
    "artifact.picture_parts": (_params, { answer }) => answer({ parts: null }),
    "artifact.preview": ({ id }, { refuse }) => {
      if (this.stillDrawing.delete(id))
        return refuse({
          code: RPC_ERROR_CODES.UNAVAILABLE,
          message: "Atlas is still drawing these pages.",
        });
      refuse({
        code: RPC_ERROR_CODES.INVALID_PARAMS,
        message: "A rendered preview is unavailable. Download the original to open it.",
      });
    },
    "artifact.sheets": ({ id }, { answer, refuse }) => {
      const sheets = this.publishedSheets.get(id);
      if (!sheets)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "Not a readable workbook.",
        });
      answer({ sheets, drive_state: this.driveStates.get(id) ?? null });
    },
    "artifact.delete": ({ id }, { answer }) => {
      const deleted = this.publishedFiles.delete(id);
      this.publishedBytes.delete(id);
      answer({ deleted });
    },
    "artifact.save_to_drive": ({ id }, { answer }) => {
      this.savedToDrive.push(id);
      answer(this.driveAnswer);
    },
    "artifact.publish": (_params, { refuse }) =>
      refuse({
        code: RPC_ERROR_CODES.UNAVAILABLE,
        message: "No cloud publication scripted.",
      }),
    "github.repositories": (_params, { answer }) =>
      answer({
        repositories: [{ id: 1, full_name: "acme/private", private: true, default_branch: "main" }],
        selected_ids: this.githubSelected,
      }),
    "github.select": ({ repository_ids }, { answer }) => {
      this.githubSelected = repository_ids;
      answer({ accepted: true });
    },
    "github.pr_preview": ({ owner, repo, number }, { answer }) =>
      answer({ pr: this.prPreviews.get(`${owner}/${repo}#${number}`) ?? null }),
    "links.titles": ({ urls }, { answer }) =>
      answer({
        titles: urls
          .map((url) => this.linkTitles.get(url))
          .filter((item): item is LinkTitle => item !== undefined),
      }),
  };
}

/** What a chat was last told, as a window following it again hears it: without its page or task. */
export const told = (last: ComputerUpdatePayload | undefined): ComputerUpdatePayload | null =>
  last ? { ...last, page_title: null, page_url: null, task_id: null } : null;
