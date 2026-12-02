// Where a link leads in the main window (old Atlas apps/desktop/src/renderer/views/atlas/
// TrailScreen.tsx `open`): a Trail record's, or a source's. A link to a page not in Atlas yet leads
// nowhere, so what offers it stays disabled; each page joins here as it is ported.
import type { Link } from "../../api/trail";
import type { Section } from "./nav";
import type { NavOpts } from "./nav-stack";
import { useNavigator } from "../../store/nav";

/** The Trail's id for a file open beside its list. */
export const trailIdOfFile = (fileId: string) => `f:${fileId}`;

/** The file a Trail id opens, or null when it opens none. */
export const fileOnTrail = (id: string | null) => (id?.startsWith("f:") ? id.slice(2) : null);

export function placeOf(link: Link): { section: Section; opts?: NavOpts } | null {
  switch (link.to) {
    case "document":
      return { section: "documents", opts: { id: link.id } };
    case "file":
      return { section: "trail", opts: { id: trailIdOfFile(link.id) } };
    case "session":
      return { section: "session", opts: { id: link.id } };
    case "person":
      return { section: "person", opts: { id: link.id } };
    case "meeting":
      return { section: "meeting", opts: { id: link.id } };
    case "routines":
      return { section: "routines" };
    case "card":
      return { section: "approvals", opts: { id: link.id } };
    case "memory":
      return { section: "memory", opts: link.tab ? { tab: link.tab } : undefined };
    case "settings":
      return { section: "settings", opts: link.tab ? { tab: link.tab } : undefined };
    default:
      return null;
  }
}

/** Following links: whether one leads anywhere yet, and going there. */
export function useLinks() {
  const navigator = useNavigator();
  return {
    leads: (link: Link | undefined) => !!link && placeOf(link) !== null,
    follow: (link: Link) => {
      const place = placeOf(link);
      if (place) navigator.go(place.section, place.opts);
    },
  };
}
