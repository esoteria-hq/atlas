// Whether a folder can be `up --files`'s stand-in home. Files finds files through Spotlight, which
// never indexes a hidden folder or anything under one (.verify/, a worktree's .claude/), nor the
// system's temporary folders (/tmp, /private, /var), so a run over one reads nothing.

/** Why `folder` (absolute) can't be the stand-in home for this Mac's `home`; null when it can. */
export function standInRefusal(folder, home) {
  if (folder === home || home.startsWith(`${folder}/`))
    return "--files must be a stand-in home folder, never this Mac's own home or above it";
  const hidden = folder.split("/").find((part) => part.startsWith("."));
  if (hidden)
    return (
      `--files needs a folder Spotlight indexes, and ${folder} is under the hidden folder ` +
      `${hidden}: use one such as ~/atlas-verify-files-home`
    );
  if (/^\/(tmp|private|var)(\/|$)/.test(folder))
    return (
      `--files needs a folder Spotlight indexes, and it skips ${folder}: ` +
      "use one such as ~/atlas-verify-files-home"
    );
  return null;
}
