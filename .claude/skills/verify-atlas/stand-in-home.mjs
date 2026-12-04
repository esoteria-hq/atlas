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

/** `config` (a profile's config.yaml) with its `files:` setting for a run: Files off where the
 * engine reads them itself (`atlas/devices/local_folders.py`, a Linux engine), unless `standIn` is
 * the run's stand-in home, whose Desktop, Documents and Downloads it reads instead of the
 * computer's own. Every other setting stays as written. */
export function filesSetting(config, standIn) {
  const kept = [];
  let inFiles = false;
  for (const line of config.split("\n")) {
    if (/^files:/.test(line)) inFiles = true;
    else if (inFiles && !/^\s/.test(line)) inFiles = false;
    if (!inFiles && line !== "") kept.push(line);
  }
  const setting = standIn ? `files:\n  home: ${JSON.stringify(standIn)}` : "files: false";
  return [...kept, setting].join("\n") + "\n";
}
