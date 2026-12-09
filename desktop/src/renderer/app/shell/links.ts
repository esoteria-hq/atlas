// Where a link leads in the main window: a Trail record's, or a source's.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/TrailScreen.tsx `open`.
import type { Link } from "../../api/trail";
import type { Section } from "./nav";
import type { NavOpts } from "../../lib/nav-stack";
import { useNavigator } from "../../store/nav";

export const trailIdOfFile = (fileId: string) => `f:${fileId}`;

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
