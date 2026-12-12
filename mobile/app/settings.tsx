import Constants from "expo-constants";
import { router, useLocalSearchParams } from "expo-router";
import { View } from "react-native";
import {
  Camera,
  Mic,
  RefreshCw,
  CircleUserRound,
  Shield,
  MessageCircle,
  Check,
  LockKeyhole,
  ListChecks,
  SunMoon,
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
import { useTheme, type Appearance } from "../src/theme";
import { Page, Card, Row, Label } from "../src/ui";

const themes: Record<Appearance, string> = {
  system: "System",
  light: "Light",
  dark: "Dark",
  obsidian: "Obsidian",
};
function AppearancePage() {
  const { appearance, change, colors } = useTheme();
  return (
    <Card style={{ paddingVertical: 4, gap: 0 }}>
      {(Object.keys(themes) as Appearance[]).map((id) => (
        <Row
          key={id}
          title={themes[id]}
          end={
            appearance === id ? (
              <Check color={colors.ink} size={19} />
            ) : (
              <View />
            )
          }
          onPress={() => change(id)}
        />
      ))}
    </Card>
  );
}
const pages = [
  { id: "account", title: "Account", icon: CircleUserRound, page: Identity },
  {
    id: "appearance",
    title: "Appearance",
    icon: SunMoon,
    page: AppearancePage,
  },
  { id: "review", title: "Auto-review", icon: ListChecks, page: Rules },
  { id: "bringing", title: "What Atlas brings", icon: Mail, page: Bringing },
  { id: "skills", title: "Skills", icon: BookOpen, page: Skills },
  { id: "safety", title: "Safety and spend", icon: Shield, page: Safety },
  { id: "privacy", title: "Privacy", icon: LockKeyhole, page: Privacy },
  { id: "permissions", title: "Permissions", icon: Camera, page: Permissions },
  { id: "voice", title: "Voice & keys", icon: Mic, page: Voice },
  { id: "updates", title: "Updates", icon: RefreshCw, page: Updates },
  { id: "feedback", title: "Tell us", icon: MessageCircle, page: Feedback },
];
export default function Settings() {
  const { tab } = useLocalSearchParams<{ tab?: string }>();
  const found = pages.find((page) => page.id === tab);
  if (found)
    return (
      <Page key={found.id} title={found.title} back>
        <found.page />
      </Page>
    );
  return (
    <Page title="Settings" back>
      <Card style={{ gap: 0, paddingVertical: 4 }}>
        {pages.map((page) => (
          <Row
            key={page.id}
            icon={page.icon}
            title={page.title}
            onPress={() =>
              router.push({ pathname: "/settings", params: { tab: page.id } })
            }
          />
        ))}
      </Card>
      <Card style={{ paddingVertical: 4, gap: 0 }}>
        <Row
          title="Notifications"
          icon={Bell}
          onPress={() => router.push("/notifications")}
        />
        <Row title="Vault" icon={Vault} onPress={() => router.push("/vault")} />
        <Row title="Models" icon={Cpu} onPress={() => router.push("/models")} />
        <Row
          title="Coding"
          icon={Code}
          onPress={() => router.push("/coding")}
        />
        <Row
          title="Web search"
          icon={Globe}
          onPress={() => router.push("/web-search")}
        />
        <Row
          icon={Server}
          title="Where Atlas runs"
          detail="Accounts, devices and sign-out"
          onPress={() => router.push("/account")}
        />
      </Card>
      <Label size={14} tone="muted" style={{ textAlign: "center" }}>
        Atlas for iPhone · {Constants.expoConfig?.version}
      </Label>
    </Page>
  );
}
