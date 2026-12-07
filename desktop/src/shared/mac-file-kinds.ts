// What a file on the Mac is, for chat, by its name: the kinds the engine's MacFileKind names.
import type { MacFileKind } from "../contract/generated";

/** The most a Mac file card previews: past it, the user opens the file in its own app. */
export const MOST_PREVIEWED = 25 * 1024 * 1024;

const BY_EXTENSION: Record<string, MacFileKind> = {
  ".pdf": "pdf",
  ".doc": "document",
  ".docx": "document",
  ".pages": "document",
  ".rtf": "document",
  ".odt": "document",
  ".xls": "spreadsheet",
  ".xlsx": "spreadsheet",
  ".numbers": "spreadsheet",
  ".csv": "spreadsheet",
  ".tsv": "spreadsheet",
  ".ods": "spreadsheet",
  ".ppt": "presentation",
  ".pptx": "presentation",
  ".key": "presentation",
  ".odp": "presentation",
  ".png": "image",
  ".jpg": "image",
  ".jpeg": "image",
  ".gif": "image",
  ".heic": "image",
  ".tif": "image",
  ".tiff": "image",
  ".webp": "image",
  ".svg": "image",
  ".txt": "text",
  ".md": "text",
  ".markdown": "text",
  ".json": "text",
  ".yaml": "text",
  ".yml": "text",
  ".html": "text",
  ".htm": "text",
  ".xml": "text",
};

/** Folders macOS shows as one file (a Keynote deck saved as a package). */
const PACKAGES = new Set([".key", ".pages", ".numbers"]);

export function kindOf(name: string, isFolder: boolean): MacFileKind {
  const dot = name.lastIndexOf(".");
  const extension = dot > 0 ? name.slice(dot).toLowerCase() : "";
  if (isFolder && !PACKAGES.has(extension)) return "folder";
  return BY_EXTENSION[extension] ?? "other";
}
