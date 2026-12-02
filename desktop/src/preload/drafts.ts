// Draft text and attachment copies carried by the local desktop bridge.
export interface DraftFile {
  name: string;
  type: string;
  modified: number;
  bytes: Uint8Array;
}
export type DraftSnapshot = Record<string, { text: string; files: DraftFile[] }>;
export interface DraftBridge {
  read(): { drafts: DraftSnapshot; error: string | null };
  /** Resolves with null once the words are on disk, else why they aren't. */
  setText(key: string, text: string): Promise<string | null>;
  setFiles(key: string, files: DraftFile[]): Promise<string | null>;
}
