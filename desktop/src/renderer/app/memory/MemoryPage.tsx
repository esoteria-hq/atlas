// Memory: the short overview by default, and the memory files a section at a time.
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
    crumbs: name
      ? [["Settings", ["settings", { tab: "privacy" }]], ["What Atlas knows", ["memory"]], [name]]
      : [["Settings", ["settings", { tab: "privacy" }]], ["What Atlas knows"]],
  });
  if (section) return <FileDetails section={section} />;
  return <MemoryOverview />;
}
