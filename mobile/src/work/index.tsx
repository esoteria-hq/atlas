import { useState } from "react";
import { ActivityIndicator, Pressable, View } from "react-native";
import { router } from "expo-router";
import { useQuery } from "@tanstack/react-query";
import {
  ChevronRight,
  ChartNoAxesCombined,
  Megaphone,
  Wallet,
  Layers,
  PenLine,
  ListChecks,
  Clock,
  Check,
} from "lucide-react-native";
import type {
  TaskView,
  ApprovalCard,
} from "../../../desktop/src/contract/generated";
import { useApprovals } from "../decisions";
import { Composer } from "../chat";
import { useAtlas } from "../runtime";
import { useColors } from "../theme";
import { Button, Card, Label, Page, Problem, Row, Section } from "../ui";
import { ongoing, taskStatus } from "./model";

export const areas = [
  {
    id: "sales",
    title: "Sales",
    detail: "Deals, outreach and buyer follow-ups",
    icon: ChartNoAxesCombined,
  },
  {
    id: "marketing",
    title: "Marketing",
    detail: "Plans, content and competitors",
    icon: Megaphone,
  },
  {
    id: "finance",
    title: "Finance",
    detail: "Cash flow, spending and books",
    icon: Wallet,
  },
  {
    id: "operations",
    title: "Operations",
    detail: "Vendors, scheduling and routines",
    icon: Layers,
  },
] as const;
export type Area = (typeof areas)[number];
export const openTask = (id: string) =>
  router.push({ pathname: "/task", params: { id } });
export const openChat = (id: string) =>
  router.push({ pathname: "/chat", params: { id } });

export function useWork() {
  const { engine, online } = useAtlas();
  const approvals = useApprovals();
  const tasks = useQuery({
    queryKey: ["chats", "work-tasks"],
    enabled: online,
    queryFn: async () =>
      (await engine.request("task.list", {})).tasks
        .filter((t) => !t.parent_id && !t.superseded)
        .sort((a, b) => b.updated_at - a.updated_at),
    refetchInterval: (q) => (q.state.data?.some(ongoing) ? 10000 : false),
  });
  return {
    waiting: approvals.data?.waiting ?? [],
    tasks: tasks.data ?? [],
    loading: tasks.isLoading || approvals.isLoading,
    refreshing: tasks.isRefetching || approvals.isRefetching,
    error: tasks.error || approvals.error,
    refresh: () => {
      void approvals.refetch();
      void tasks.refetch();
    },
  };
}

export function NeedsList({ cards }: { cards: ApprovalCard[] }) {
  const [all, show] = useState(false);
  if (!cards.length) return null;
  return (
    <Section title={"Needs you · " + cards.length}>
      <Card style={{ paddingVertical: 6 }}>
        {cards.slice(0, all ? undefined : 2).map((card) => (
          <Row
            key={card.id}
            icon={Check}
            title={card.heading || card.summary}
            detail={card.row_detail || undefined}
            onPress={() =>
              router.push({ pathname: "/approval", params: { id: card.id } })
            }
          />
        ))}
        {cards.length > 2 && (
          <Button
            title={all ? "Show less" : "Show all"}
            onPress={() => show(!all)}
          />
        )}
      </Card>
    </Section>
  );
}

export function TaskList({
  items,
  title,
}: {
  items: TaskView[];
  title: string;
}) {
  const [all, set] = useState(false);
  if (!items.length) return null;
  return (
    <Section title={title + " · " + items.length}>
      {items.slice(0, all ? undefined : 4).map((t) => (
        <Pressable
          accessibilityRole="button"
          key={t.id}
          onPress={() => openTask(t.id)}
          style={{
            flexDirection: "row",
            alignItems: "center",
            gap: 12,
            minHeight: 52,
          }}
        >
          <View style={{ flex: 1, gap: 3 }}>
            <Label numberOfLines={2}>
              {t.description || t.instruction || "Task"}
            </Label>
            <Label tone="muted" size={14} numberOfLines={2}>
              {t.held_line || t.status_line || taskStatus(t)}
            </Label>
          </View>
          <ChevronRight size={17} color="#797783" />
        </Pressable>
      ))}
      {items.length > 4 && (
        <Button
          title={all ? "Show fewer" : "Show all tasks"}
          onPress={() => set(!all)}
        />
      )}
    </Section>
  );
}

export function Work() {
  const c = useColors();
  const work = useWork();
  const active = work.tasks.filter(ongoing);
  const { online } = useAtlas();
  return (
    <Page
      title="Work"
      refresh={online ? work.refresh : undefined}
      refreshing={work.refreshing}
      footer={<Composer />}
    >
      <Problem error={work.error} retry={work.refresh} />
      {work.loading && <ActivityIndicator color={c.muted} />}
      <NeedsList cards={work.waiting} />
      <Section title="Areas">
        <View
          style={{
            flexDirection: "row",
            flexWrap: "wrap",
            justifyContent: "space-between",
            rowGap: 12,
          }}
        >
          {areas.map(({ id, title, icon: Icon, detail }) => {
            const count = active.filter((t) => t.area === id).length;
            return (
              <Pressable
                key={id}
                accessibilityRole="button"
                accessibilityLabel={title}
                onPress={() =>
                  router.push({ pathname: "/area", params: { id } })
                }
                style={({ pressed }) => ({
                  width: "48.5%",
                  gap: 8,
                  padding: 14,
                  borderWidth: 1,
                  borderRadius: 17,
                  borderColor: c.line,
                  backgroundColor: pressed ? c.fill : c.surface,
                })}
              >
                <View
                  style={{
                    flexDirection: "row",
                    alignItems: "center",
                    justifyContent: "space-between",
                    paddingBottom: 8,
                  }}
                >
                  <Icon size={22} strokeWidth={1.6} color={c.ink} />
                  <ChevronRight size={16} color={c.muted} />
                </View>
                <Label size={17} strong>
                  {title}
                </Label>
                <Label size={14} tone="muted">
                  {count ? count + " under way" : detail}
                </Label>
              </Pressable>
            );
          })}
        </View>
      </Section>
      <Section title="Studio">
        <Card style={{ paddingVertical: 6 }}>
          <Row
            title="Make"
            detail="Decks, documents and pictures"
            icon={PenLine}
            onPress={() => router.push("/make")}
          />
        </Card>
      </Section>
      <TaskList title="Under way" items={active} />
      <TaskList
        title="Recent tasks"
        items={work.tasks.filter((t) => !ongoing(t))}
      />
      <Row
        title="Activity"
        detail="What Atlas did"
        icon={Clock}
        onPress={() => router.push("/activity")}
      />
      <Row
        title="Routines"
        icon={ListChecks}
        onPress={() => router.push("/routines")}
      />
    </Page>
  );
}
