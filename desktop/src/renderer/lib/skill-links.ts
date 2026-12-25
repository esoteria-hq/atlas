// Parsing markdown skill link hrefs (`atlas-skill:<id>` and `sand-workflow:<id>`).

type SkillHrefScheme = "atlas-skill" | "sand-workflow";

interface SkillLinkTarget {
  scheme: SkillHrefScheme;
  id: string;
}

const SKILL_HREF = /^(atlas-skill|sand-workflow):(.+)$/i;

function decodeSafe(raw: string): string {
  try {
    return decodeURIComponent(raw);
  } catch {
    return raw;
  }
}

/** Parses an `atlas-skill:<id>` or `sand-workflow:<id>` href, or returns null. */
export function parseSkillHref(href: string | undefined): SkillLinkTarget | null {
  if (!href) return null;
  const match = SKILL_HREF.exec(href.trim());
  if (!match?.[1] || !match[2]) return null;
  const id = decodeSafe(match[2]).trim();
  if (!id) return null;
  const scheme = match[1].toLowerCase() === "sand-workflow" ? "sand-workflow" : "atlas-skill";
  return { scheme, id };
}
