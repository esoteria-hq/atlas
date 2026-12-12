import { setupFor } from "../src/settings/preferences";
import { useEffect, useState } from "react";
import { Pressable, View, ActivityIndicator } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  House,
  Cpu,
  LayoutGrid,
  Users,
  Search,
  Activity,
  FolderOpen,
  FileText,
  Menu,
  CircleUserRound,
  Check,
  MessagesSquare,
  CalendarDays,
  Settings,
  Repeat,
  Brain,
  Blocks,
} from "lucide-react-native";
import { Needs, DecisionQueue, useApprovals } from "../src/decisions";
import { useUpdates, Entry } from "../src/collections";
import { Work, useWork } from "../src/work";
import { Chats, Composer } from "../src/chat";
import { Lockup, Orb } from "../src/brand";
import { useColors } from "../src/theme";
import { useAtlas } from "../src/runtime";
import {
  IconButton,
  Capsule,
  Row,
  Card,
  Page,
  Label,
  Problem,
  Section,
} from "../src/ui";

function Home() {
  const { engine, online, cache } = useAtlas();
  const [dismissed, dismiss] = useState(
    () => cache.get("setup.skipped") === "yes",
  );
  const model = useQuery({
    queryKey: ["model", "language"],
    enabled: online,
    queryFn: () => engine.request("model_key.get", {}),
  });
  const c = useColors();
  const active = useWork().tasks.find(
    (t) => t.status === "running" || t.status === "ready",
  );
  const updates = useUpdates();
  const approvals = useApprovals();
  const queries = useQueryClient();
  const [now, tick] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => tick(Date.now()), 30000);
    return () => clearInterval(timer);
  }, []);
  const start = new Date(now);
  start.setHours(0, 0, 0, 0);
  const end = new Date(start);
  end.setDate(end.getDate() + 1);
  const today = useQuery({
    queryKey: ["calendar", "home", start.toISOString()],
    enabled: online,
    meta: { cache: true },
    queryFn: () =>
      engine.request("calendar.list", {
        start: start.toISOString(),
        end: end.toISOString(),
      }),
  });
  const next = today.data?.meetings
    .filter((m) => !m.declined && Date.parse(m.end) > now)
    .sort((a, b) => Date.parse(a.start) - Date.parse(b.start))[0];
  const chats = useQuery({
    queryKey: ["chats", "home"],
    enabled: online,
    meta: { cache: true },
    queryFn: () => engine.request("session.list", { limit: 5 }),
  });
  const setup =
    online && model.data
      ? setupFor(
          model.data.use,
          !active &&
            approvals.data?.waiting.length === 0 &&
            chats.data?.sessions.length === 0 &&
            updates.data?.length === 0,
          today.data?.calendar !== "off",
          dismissed,
        )
      : null;
  const refresh = () => void queries.invalidateQueries();
  return (
    <Page
      footer={<Composer />}
      title={<Lockup width={85} />}
      right={
        <View style={{ flexDirection: "row" }}>
          <IconButton
            label="Search Atlas"
            icon={Search}
            onPress={() => router.push("/search")}
          />
          <IconButton
            label="Your Atlas"
            icon={CircleUserRound}
            onPress={() => router.push("/account")}
          />
        </View>
      }
      refresh={online ? refresh : undefined}
      refreshing={today.isRefetching || chats.isRefetching}
    >
      {active && (
        <Capsule
          title={active.status_line || "Working on your request"}
          onPress={() =>
            router.push({ pathname: "/task", params: { id: active.id } })
          }
        />
      )}
      {setup === "provider" && (
        <Card>
          <Row
            icon={Cpu}
            title={
              model.data?.use === "key-refused"
                ? "Update your model key"
                : "Choose a model"
            }
            detail="Connect a provider so Atlas can respond."
            onPress={() =>
              router.push({
                pathname: "/models",
                params: { section: "language" },
              })
            }
          />
        </Card>
      )}
      <Problem error={today.error || chats.error} retry={refresh} />
      {today.isLoading && <ActivityIndicator color={c.muted} />}
      {today.data?.calendar === "connected" && (
        <Section title="Today">
          {next ? (
            <Pressable
              accessibilityRole="button"
              onPress={() =>
                router.push({
                  pathname: "/meeting",
                  params: {
                    id: next.id,
                    start: next.start,
                    connection: next.connection_id || "",
                  },
                })
              }
              style={{ flexDirection: "row", alignItems: "center", gap: 12 }}
            >
              <Label size={15} tone="muted">
                {next.all_day
                  ? "All day"
                  : new Date(next.start).toLocaleTimeString(undefined, {
                      hour: "numeric",
                      minute: "2-digit",
                    })}
              </Label>
              <View
                style={{
                  backgroundColor: c.fill,
                  flex: 1,
                  borderLeftWidth: 2,
                  borderLeftColor: c.ink,
                  borderTopRightRadius: 12,
                  borderBottomRightRadius: 12,
                  padding: 12,
                  gap: 3,
                }}
              >
                <Label strong>{next.title}</Label>
                <Label tone="muted" size={14}>
                  {next.all_day
                    ? next.location || "All day"
                    : Math.round(
                        (Date.parse(next.end) - Date.parse(next.start)) / 60000,
                      ) + " min"}
                  {next.brief_id ? " · Brief ready" : ""}
                </Label>
              </View>
            </Pressable>
          ) : (
            <Row
              onPress={() => router.push("/calendar")}
              icon={CalendarDays}
              title={
                today.data.incomplete
                  ? "Some calendars couldn’t load"
                  : "No more meetings today"
              }
            />
          )}
        </Section>
      )}
      {setup === "apps" || setup === "ready" ? (
        <View
          style={{
            flexGrow: 1,
            alignItems: "center",
            justifyContent: "center",
            paddingVertical: 28,
            gap: 12,
          }}
        >
          <Orb size={92} />
          <Label strong size={24} style={{ textAlign: "center" }}>
            What can I help with?
          </Label>
          <Label tone="muted" style={{ textAlign: "center" }}>
            Ask a question, attach a file or give Atlas a task.
          </Label>
        </View>
      ) : (
        <DecisionQueue />
      )}
      {setup === "apps" && (
        <Section title="Get started">
          <Card style={{ paddingVertical: 4, gap: 0 }}>
            <Row
              icon={Blocks}
              title="Connect an app"
              detail="Bring your calendar and inbox into Atlas."
              onPress={() => router.push("/connectors")}
            />
            <Row
              icon={CircleUserRound}
              title="Your profile"
              detail="Choose what Atlas calls you."
              onPress={() =>
                router.push({
                  pathname: "/settings",
                  params: { tab: "account" },
                })
              }
            />
            <Row
              icon={MessagesSquare}
              title="Start a conversation"
              onPress={() => router.push("/chat")}
            />
            <Pressable
              accessibilityRole="button"
              onPress={() => {
                cache.set("setup.skipped", "yes");
                dismiss(true);
              }}
              style={{
                minHeight: 44,
                justifyContent: "center",
                alignItems: "center",
              }}
            >
              <Label tone="muted" size={15}>
                Dismiss
              </Label>
            </Pressable>
          </Card>
        </Section>
      )}
      {!!updates.data?.length && (
        <Section title="Updates">
          <View>
            {updates.data.slice(0, 3).map((item) => (
              <Entry
                key={item.id}
                title={item.text}
                detail={item.detail || undefined}
                icon={Activity}
                onPress={() =>
                  item.link?.to === "document"
                    ? router.push({
                        pathname: "/document",
                        params: { id: item.link.id },
                      })
                    : router.push({
                        pathname: "/activity",
                        params: { id: item.id },
                      })
                }
              />
            ))}
          </View>
        </Section>
      )}
      {!!chats.data?.sessions.length && (
        <Section title="Recent chats">
          <Card style={{ paddingVertical: 4, gap: 0 }}>
            {chats.data.sessions.map((chat, i) => (
              <View
                key={chat.id}
                style={{ borderTopWidth: i ? 1 : 0, borderTopColor: c.line }}
              >
                <Row
                  icon={MessagesSquare}
                  title={chat.title || "New chat"}
                  detail={chat.preview?.slice(0, 90)}
                  onPress={() =>
                    router.push({ pathname: "/chat", params: { id: chat.id } })
                  }
                />
              </View>
            ))}
          </Card>
        </Section>
      )}
    </Page>
  );
}
function More() {
  const { profile } = useAtlas();
  return (
    <Page title="More">
      <Card>
        <Row
          icon={CircleUserRound}
          title="Your Atlas"
          detail={profile.name}
          onPress={() => router.push("/account")}
        />
      </Card>
      <Card style={{ paddingVertical: 6, gap: 1 }}>
        <Row
          title="Calendar"
          icon={CalendarDays}
          onPress={() => router.push("/calendar")}
        />
        <Row
          title="People"
          icon={Users}
          onPress={() => router.push("/people")}
        />
        <Row
          title="Documents"
          icon={FileText}
          onPress={() => router.push("/documents")}
        />
        <Row
          title="Files"
          icon={FolderOpen}
          onPress={() => router.push("/files")}
        />
        <Row
          title="Routines"
          icon={Repeat}
          onPress={() => router.push("/routines")}
        />
        <Row
          title="Memory"
          icon={Brain}
          onPress={() => router.push("/memory")}
        />
        <Row
          title="Activity"
          icon={Activity}
          onPress={() => router.push("/activity")}
        />
      </Card>
      <Card style={{ gap: 0, paddingVertical: 4 }}>
        <Row
          title="Connected apps"
          icon={Blocks}
          onPress={() => router.push("/connectors")}
        />
        <Row
          title="Settings"
          icon={Settings}
          onPress={() => router.push("/settings")}
        />
      </Card>
    </Page>
  );
}
const tabs = [
  { id: "home", title: "Home", icon: House, page: Home },
  { id: "needs", title: "Needs you", icon: Check, page: Needs },
  { id: "work", title: "Work", icon: LayoutGrid, page: Work },
  { id: "chats", title: "Chats", icon: MessagesSquare, page: Chats },
  { id: "more", title: "More", icon: Menu, page: More },
];
export default function Index() {
  const c = useColors();
  const { tab } = useLocalSearchParams<{ tab?: string }>();
  const current = tabs.find((item) => item.id === tab) ?? tabs[0];
  const count = useApprovals().data?.waiting.length ?? 0;
  const { bottom } = useSafeAreaInsets();
  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      <current.page />
      <View
        style={{
          paddingBottom: Math.max(bottom, 6),
          paddingTop: 5,
          borderTopWidth: 1,
          borderTopColor: c.line,
          flexDirection: "row",
        }}
      >
        {tabs.map(({ id, icon: Icon, title }) => {
          const active = id === current.id;
          return (
            <Pressable
              key={id}
              accessibilityRole="tab"
              accessibilityState={{ selected: active }}
              accessibilityLabel={
                id === "needs" && count ? title + ", " + count : title
              }
              onPress={() => router.setParams({ tab: id })}
              style={{ flex: 1, minHeight: 52, alignItems: "center", gap: 2 }}
            >
              <View
                style={{
                  flexDirection: "row",
                  alignItems: "center",
                  justifyContent: "center",
                  gap: 2,
                  minWidth: 50,
                  paddingVertical: 3,
                  paddingHorizontal: 5,
                  borderRadius: 18,
                  backgroundColor: active ? c.fill : "transparent",
                }}
              >
                <Icon
                  size={20}
                  color={active ? c.ink : c.muted}
                  strokeWidth={active ? 2 : 1.55}
                />
                {id === "needs" && count > 0 && (
                  <View
                    style={{
                      minWidth: 15,
                      paddingHorizontal: 4,
                      borderRadius: 12,
                      backgroundColor: c.ink,
                      alignItems: "center",
                    }}
                  >
                    <Label size={10} strong style={{ color: c.bg }}>
                      {count > 99 ? "99+" : count}
                    </Label>
                  </View>
                )}
              </View>
              <Label
                numberOfLines={1}
                size={12}
                strong={active}
                tone={active ? "ink" : "muted"}
              >
                {title}
              </Label>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}
