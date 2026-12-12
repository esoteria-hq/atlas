import { router, useLocalSearchParams } from "expo-router";
import { View } from "react-native";
import {
  CircleUserRound,
  Shield,
  MessageCircle,
  Check,
  LockKeyhole,
  ListChecks,
  SunMoon,
  BookOpen,
  Bell,
  Server,
  Cpu,
  Vault,
} from "lucide-react-native";
import { Identity, Safety, Feedback, Privacy } from "../src/settings/general";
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
  { id: "bringing", title: "What Atlas brings", icon: Bell, page: Bringing },
  { id: "skills", title: "Skills", icon: BookOpen, page: Skills },
  { id: "safety", title: "Safety and spend", icon: Shield, page: Safety },
  { id: "privacy", title: "Privacy", icon: LockKeyhole, page: Privacy },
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
        <Row title="Vault" icon={Vault} onPress={() => router.push("/vault")} />
        <Row title="Models" icon={Cpu} onPress={() => router.push("/models")} />
        <Row
          icon={Server}
          title="Where Atlas runs"
          detail="Switch, connect or sign out"
          onPress={() => router.push("/account")}
        />
      </Card>
      <Label size={14} tone="muted" style={{ textAlign: "center" }}>
        Atlas for iPhone
      </Label>
    </Page>
  );
}
