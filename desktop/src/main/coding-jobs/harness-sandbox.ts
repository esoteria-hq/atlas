// Boundary validation for custom open-source ACP coding harness state folders on macOS and Linux.

const SEGMENT = /^[A-Za-z0-9._-]+$/;
const FORBIDDEN_ROOTS = new Set([
  ".ssh",
  ".aws",
  ".docker",
  ".kube",
  ".azure",
  ".gnupg",
  ".vercel",
  ".fly",
  ".supabase",
  ".railway",
  ".terraform.d",
  ".wrangler",
  ".claude",
  ".codex",
  ".pi",
  ".git",
  ".netrc",
  "Atlas",
  "Library",
  "coding-jobs",
  "chats",
  "routines",
  "uploads",
  "downloads",
  "earlier",
]);
const SHARED_XDG_ROOTS = new Set([".config", ".local", ".local/share", ".local/state", ".cache"]);
const FORBIDDEN_PREFIXES = [
  ".config/gh",
  ".config/git",
  ".config/glab-cli",
  ".config/gcloud",
  ".config/opencode",
  ".local/share/opencode",
  ".local/share/atlas-claude-code",
  ".local/share/atlas-codex",
  ".local/share/atlas-pi",
  ".local/share/claude",
  ".local/state/claude",
];

/** Returns true when `path` is a safe relative dotfolder under `$HOME` for a custom ACP harness. */
export function isSafeHarnessStateDir(path: string): boolean {
  if (!path || path.length > 120) return false;
  if (path.startsWith("/") || path.endsWith("/") || path.includes("//") || path.includes("\\")) {
    return false;
  }
  const parts = path.split("/");
  if (parts.length > 4) return false;
  for (const segment of parts) {
    if (segment === "." || segment === ".." || !SEGMENT.test(segment)) return false;
    if (segment.startsWith(".env")) return false;
  }
  const first = parts[0];
  if (!first || !first.startsWith(".")) return false;
  if (FORBIDDEN_ROOTS.has(first) || SHARED_XDG_ROOTS.has(path)) return false;
  for (const prefix of FORBIDDEN_PREFIXES) {
    if (path === prefix || path.startsWith(`${prefix}/`)) return false;
  }
  return true;
}

/** Filters and deduplicates custom ACP harness state folders at the sandbox boundary. */
export function safeHarnessStateDirs(dirs: readonly string[] | undefined): string[] {
  if (!dirs || dirs.length === 0) return [];
  const kept: string[] = [];
  const seen = new Set<string>();
  for (const raw of dirs) {
    if (!isSafeHarnessStateDir(raw) || seen.has(raw)) continue;
    seen.add(raw);
    kept.push(raw);
    if (kept.length >= 4) break;
  }
  return kept;
}
