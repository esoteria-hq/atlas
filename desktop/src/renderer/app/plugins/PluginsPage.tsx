// Plugins: one hub for Teammates, user-facing Skills, and Connectors.
import { useStore } from "@nanostores/react";
import { useState } from "react";
import { useConnectors } from "../../api/connectors";
import { useCustomMcp } from "../../api/custom-mcp";
import { useLocalConnectors } from "../../api/local-connectors";
import { useSkills } from "../../api/skills";
import { useTeammates } from "../../api/teammates";
import { Icon } from "../../components/icon";
import { Page, Tabs, type TabSpec } from "../../components/page";
import { Button } from "../../components/ui/button";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import {
  AddCustomConnector,
  ConnectorsBody,
  connectedCount,
  lostIds,
  setupIds,
} from "../connectors";
import { useScreenMeta } from "../shell/screen-meta";
import { NewTeammateDialog } from "../teammates/NewTeammateDialog";
import { isUserFacingSkill, NewSkillModal, SkillsTab } from "./SkillsTab";
import { TeammatesTab } from "./TeammatesTab";

export type PluginsTab = "teammates" | "skills" | "connectors";

function tabOf(raw: string | null | undefined): PluginsTab {
  if (raw === "skills" || raw === "connectors") return raw;
  return "teammates";
}

const counted = (count: number | undefined) => (count === undefined ? {} : { count });

export function PluginsPage({
  at,
}: {
  /** The tab a place of its own opens on. */
  at?: PluginsTab;
}) {
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const current = at ?? tabOf(nav.tab);
  useScreenMeta({ crumbs: [["Plugins"]] });

  const offline = useOffline();
  const [newTeammateOpen, setNewTeammateOpen] = useState(false);
  const [newSkillOpen, setNewSkillOpen] = useState(false);
  // Each tab draws its own Find and menu here, at the right of the one row.
  const [head, setHead] = useState<HTMLDivElement | null>(null);

  // A tab counts only what Atlas has answered.
  const team = useTeammates({ includeHidden: false }).data?.length;
  const skills = useSkills().data?.filter(isUserFacingSkill).length;
  const answered = useConnectors().data?.connectors;
  const localConnectors = useLocalConnectors();
  const customConnections = useCustomMcp().data?.connections ?? [];
  const allConnectors = [...(answered ?? []), ...localConnectors];
  const connected = answered && connectedCount(allConnectors, customConnections);
  const need =
    lostIds(allConnectors, customConnections).length +
    setupIds(allConnectors, customConnections).length;

  const setTab = (next: PluginsTab) => {
    if (next !== current) navigator.replace("plugins", { tab: next });
  };

  // Nothing can be added while Atlas is out of reach.
  const right =
    current === "teammates" ? (
      <Button variant="quiet" size="sm" disabled={offline} onClick={() => setNewTeammateOpen(true)}>
        <Icon name="plus" size="xs" />
        New teammate
      </Button>
    ) : current === "skills" ? (
      <Button variant="quiet" size="sm" disabled={offline} onClick={() => setNewSkillOpen(true)}>
        <Icon name="plus" size="xs" />
        New skill
      </Button>
    ) : (
      <AddCustomConnector />
    );

  const tabs: readonly TabSpec<PluginsTab>[] = [
    { key: "teammates", label: "Teammates", ...counted(team) },
    { key: "skills", label: "Skills", ...counted(skills) },
    {
      key: "connectors",
      label: "Connectors",
      ...counted(connected),
      ...(need > 0 ? { flag: `${need} needs you` } : {}),
    },
  ];

  return (
    <Page title="Plugins" measure="walk" right={offline ? undefined : right}>
      <div className="flex items-center gap-3">
        <Tabs label="Plugins sections" fold={false} tabs={tabs} current={current} onPick={setTab} />
        <div ref={setHead} className="ml-auto flex flex-none items-center gap-2" />
      </div>

      {current === "teammates" && (
        <TeammatesTab head={head} onNew={() => setNewTeammateOpen(true)} />
      )}
      {current === "skills" && (
        <SkillsTab head={head} onOpenConnectors={() => setTab("connectors")} />
      )}
      {current === "connectors" && <ConnectorsBody head={head} />}

      <NewTeammateDialog open={newTeammateOpen} onOpenChange={setNewTeammateOpen} />
      {newSkillOpen && <NewSkillModal onClose={() => setNewSkillOpen(false)} />}
    </Page>
  );
}
