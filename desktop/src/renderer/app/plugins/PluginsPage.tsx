// Plugins: one hub for Teammates, user-facing Skills, and Connectors.
import { useStore } from "@nanostores/react";
import { useState } from "react";
import { useConnectors } from "../../api/connectors";
import { useCustomMcp } from "../../api/custom-mcp";
import { useLocalConnectors } from "../../api/local-connectors";
import { useSkills } from "../../api/skills";
import { useTeammates, useTeammateTemplates } from "../../api/teammates";
import { Icon } from "../../components/icon";
import { Page, type Stat, Tabs, type TabSpec } from "../../components/page";
import { Button } from "../../components/ui/button";
import { useNavigator } from "../../store/nav";
import { AddCustomConnector, ConnectorsBody, connectedCount, lostIds } from "../connectors";
import { useScreenMeta } from "../shell/screen-meta";
import { NewTeammateDialog } from "../teammates/NewTeammateDialog";
import { isUserFacingSkill, NewSkillDrawer, SkillsTab } from "./SkillsTab";
import { TeammatesTab } from "./TeammatesTab";

export type PluginsTab = "teammates" | "skills" | "connectors";

function tabOf(raw: string | null | undefined): PluginsTab {
  if (raw === "skills" || raw === "connectors") return raw;
  return "teammates";
}

export function PluginsPage() {
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const current = tabOf(nav.tab);
  useScreenMeta({ crumbs: [["Plugins"]] });

  const [newTeammateOpen, setNewTeammateOpen] = useState(false);
  const [newSkillOpen, setNewSkillOpen] = useState(false);

  const teammates = useTeammates({ includeHidden: false }).data ?? [];
  const templateCount = useTeammateTemplates().data?.templates.length ?? 0;
  const skills = (useSkills().data ?? []).filter(isUserFacingSkill);
  const remoteConnectors = useConnectors().data?.connectors ?? [];
  const localConnectors = useLocalConnectors();
  const customConnections = useCustomMcp().data?.connections ?? [];
  const allConnectors = [...remoteConnectors, ...localConnectors];
  const connected = connectedCount(allConnectors, customConnections);
  const need = lostIds(allConnectors, customConnections).length;

  const setTab = (next: PluginsTab) => {
    if (next !== current) navigator.replace("plugins", { tab: next });
  };

  const stats: Stat[] = [
    ["people", teammates.length, teammates.length === 1 ? "teammate" : "teammates"],
    ["spark", skills.length, "skills"],
    ["plug", connected, connected === 1 ? "connected app" : "connected apps"],
  ];

  const right =
    current === "teammates" ? (
      <Button variant="primary" size="sm" onClick={() => setNewTeammateOpen(true)}>
        <Icon name="plus" size="xs" />
        Custom teammate
      </Button>
    ) : current === "skills" ? (
      <Button variant="primary" size="sm" onClick={() => setNewSkillOpen(true)}>
        <Icon name="plus" size="xs" />
        New skill
      </Button>
    ) : (
      <AddCustomConnector />
    );

  const tabs: readonly TabSpec<PluginsTab>[] = [
    { key: "teammates", label: "Teammates", count: templateCount },
    { key: "skills", label: "Skills", count: skills.length },
    {
      key: "connectors",
      label: "Connectors",
      count: connected,
      ...(need > 0 ? { flag: `${need} need attention` } : {}),
    },
  ];

  return (
    <Page title="Plugins" stats={stats} right={right}>
      <Tabs
        label="Plugins sections"
        look="segments"
        fold={false}
        tabs={tabs}
        current={current}
        onPick={setTab}
      />

      {current === "teammates" && <TeammatesTab />}
      {current === "skills" && (
        <SkillsTab
          onOpenTeammates={() => setTab("teammates")}
          onOpenConnectors={() => setTab("connectors")}
        />
      )}
      {current === "connectors" && <ConnectorsBody showLine />}

      <NewTeammateDialog open={newTeammateOpen} onOpenChange={setNewTeammateOpen} />
      {newSkillOpen && <NewSkillDrawer onClose={() => setNewSkillOpen(false)} />}
    </Page>
  );
}
