import Constants from "expo-constants";
import { router, useLocalSearchParams } from "expo-router";
import {
  Camera,
  Mic,
  RefreshCw,
  CircleUserRound,
  Shield,
  MessageCircle,
  LockKeyhole,
  ListChecks,
  BookOpen,
  Bell,
  Mail,
  Server,
  Cpu,
  Vault,
  Code,
  Globe,
} from "lucide-react-native";
import { Identity, Safety, Feedback, Privacy } from "../src/settings/general";
import { Permissions, Voice, Updates } from "../src/settings/device";
import { Rules, Bringing } from "../src/settings/review";
import { Skills } from "../src/settings/skills";

import { AppearanceButton } from "../src/settings/appearance";
import { Page, Card, Row, Label, Section } from "../src/ui";

const groups = [
  {
    title: "This iPhone",
    items: [
      { title: "Appearance", control: AppearanceButton },
      { title: "Notifications", icon: Bell, route: "/notifications" },
      { id: "voice", title: "Voice & keys", icon: Mic, page: Voice },
      {
        id: "permissions",
        title: "Permissions",
        icon: Camera,
        page: Permissions,
      },
    ],
  },
  {
    title: "Your Atlas",
    items: [
      {
        id: "account",
        title: "Account",
        icon: CircleUserRound,
        page: Identity,
      },
      { title: "Where Atlas runs", icon: Server, route: "/account" },
      {
        id: "bringing",
        title: "What Atlas brings",
        icon: Mail,
        page: Bringing,
      },
      { id: "review", title: "Auto-review", icon: ListChecks, page: Rules },
    ],
  },
  {
    title: "Privacy and safety",
    items: [
      { id: "privacy", title: "Privacy", icon: LockKeyhole, page: Privacy },
      { title: "Vault", icon: Vault, route: "/vault" },
      { id: "safety", title: "Safety and spend", icon: Shield, page: Safety },
    ],
  },
  {
    title: "Capabilities",
    items: [
      { id: "skills", title: "Skills", icon: BookOpen, page: Skills },
      { title: "Models", icon: Cpu, route: "/models" },
      { title: "Coding", icon: Code, route: "/coding" },
      { title: "Web search", icon: Globe, route: "/web-search" },
    ],
  },
  {
    title: "About Atlas",
    items: [
      { id: "updates", title: "Updates", icon: RefreshCw, page: Updates },
      { id: "feedback", title: "Tell us", icon: MessageCircle, page: Feedback },
    ],
  },
] as const;
type Item = (typeof groups)[number]["items"][number];
const items = groups.flatMap<Item>((group) => group.items);

function Setting({ item }: { item: Item }) {
  if ("control" in item) return <item.control />;
  return (
    <Row
      icon={item.icon}
      title={item.title}
      detail={
        "route" in item && item.route === "/account"
          ? "Accounts, devices and sign-out"
          : undefined
      }
      onPress={() =>
        router.push(
          "route" in item
            ? item.route
            : { pathname: "/settings", params: { tab: item.id } },
        )
      }
    />
  );
}

export default function Settings() {
  const { tab } = useLocalSearchParams<{ tab?: string }>();
  const found = items.find((item) => "id" in item && item.id === tab);
  if (found && "page" in found)
    return (
      <Page key={found.id} title={found.title} back>
        <found.page />
      </Page>
    );
  return (
    <Page title="Settings" back>
      {groups.map((group) => (
        <Section key={group.title} title={group.title}>
          <Card style={{ paddingVertical: 4, gap: 0 }}>
            {group.items.map((item) => (
              <Setting key={item.title} item={item} />
            ))}
          </Card>
        </Section>
      ))}
      <Label size={14} tone="muted" style={{ textAlign: "center" }}>
        Atlas for iPhone · {Constants.expoConfig?.version}
      </Label>
    </Page>
  );
}
