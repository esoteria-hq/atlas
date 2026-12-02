// Memory (old Atlas apps/desktop/src/renderer/views/atlas/MemoryScreen.tsx; old Atlas ADR-2098):
// the short overview by default, and the memory files a section at a time, which a link naming a
// section opens on that section.
import { useStore } from "@nanostores/react";
import { useNavigator } from "../../store/nav";
import { useScreenMeta } from "../shell/screen-meta";
import { FileDetails } from "./FileDetails";
import { MemoryOverview } from "./MemoryOverview";
import { isSection, SECTIONS } from "./memory-words";

export function MemoryPage() {
  const tab = useStore(useNavigator().$nav).tab;
  const section = isSection(tab) ? tab : null;
  const name = SECTIONS.find((s) => s.key === section)?.name;
  useScreenMeta({
    // Reached from Settings' Privacy (its door), so its crumb, and Escape with nothing open, go
    // back up there (Rule B.4).
    crumbs: name
      ? [["Settings", ["settings", { tab: "privacy" }]], ["What Atlas knows", ["memory"]], [name]]
      : [["Settings", ["settings", { tab: "privacy" }]], ["What Atlas knows"]],
  });
  if (section) return <FileDetails section={section} />;
  return <MemoryOverview />;
}
