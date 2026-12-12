import { Finances } from "../src/work/figures";
import { useState } from "react";
import { ActivityIndicator, View } from "react-native";
import { useLocalSearchParams, router } from "expo-router";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Pin,
  PinOff,
  MessageSquare,
  CalendarDays,
  Users,
  ListChecks,
  ChartNoAxesCombined,
  FileText,
} from "lucide-react-native";
import { type CanStart } from "../../desktop/src/contract/generated";
import { answerOf } from "../src/engine";
import { Composer, useChats } from "../src/chat";
import { useColors } from "../src/theme";
import { useAtlas } from "../src/runtime";
import {
  areas,
  type Area,
  NeedsList,
  openChat,
  TaskList,
  useWork,
} from "../src/work";
import { ongoing, starterLibrary } from "../src/work/model";
import {
  Button,
  Card,
  Field,
  IconButton,
  Label,
  Page,
  Problem,
  Row,
  Section,
} from "../src/ui";

export default function AreaRoute() {
  const { id, start } = useLocalSearchParams<{ id: string; start?: string }>();
  const area = areas.find((a) => a.id === id);
  return area ? (
    <AreaPage key={area.id} area={area} selected={start} />
  ) : (
    <Page back title="Work">
      <Label>This area is unavailable.</Label>
    </Page>
  );
}

function AreaPage({ area, selected }: { area: Area; selected?: string }) {
  const { engine, online } = useAtlas();
  const colors = useColors();
  const { id } = area;
  const [search, set] = useState("");
  const [all, show] = useState(false);
  const queries = useQueryClient();
  const work = useWork();
  const chats = useChats();
  const availability = useQuery({
    queryKey: ["connections", "work-apps"],
    enabled: online,
    queryFn: async () => {
      const [{ skills }, { connectors }] = await Promise.all([
        engine.request("skill.list", {}),
        engine.request("connector.list", {}),
      ]);
      return { skills, connectors };
    },
  });
  const key = ["connections", "starts", id];
  const library = useQuery({
    queryKey: key,
    enabled: online,
    queryFn: () => engine.request("can.list", { area: id }),
  });
  const pin = useMutation({
    mutationFn: async (start: CanStart) => {
      const result = answerOf(
        await engine.once(start.pinned ? "can.unpin" : "can.pin", {
          area: id,
          id: start.id,
        }),
      );
      queries.setQueryData(key, result);
    },
  });
  const money = useQuery({
    queryKey: ["money", "area", id],
    enabled: online,
    queryFn: () => engine.request("financial.summary", { area: id }),
  });
  const campaigns = useQuery({
    queryKey: ["chats", "campaigns"],
    enabled: online,
    queryFn: async () => (await engine.request("campaign.list", {})).campaigns,
  });
  const byArea = campaigns.data?.filter(
    (c) => c.area === id || (!c.area && id === "sales"),
  );
  const jobs = work.tasks.filter((t) => t.area === id && ongoing(t));
  const recent = chats.data?.filter(
    (chat) =>
      "area" in chat &&
      chat.area === id &&
      !jobs.some((t) => t.session_id === chat.id),
  );
  const starts = starterLibrary(
    library.data?.starts ?? [],
    availability.data?.skills ?? [],
    availability.data?.connectors ?? [],
  );
  const matches = starts.filter(({ start }) =>
    (start.title + " " + start.say + " " + start.kind)
      .toLowerCase()
      .includes(search.trim().toLowerCase()),
  );
  const refresh = () => {
    work.refresh();
    for (const read of [chats, availability, library, money, campaigns])
      void read.refetch();
  };
  const problem = availability.error || library.error;
  const loading = availability.isLoading || library.isLoading;
  const entry = starts.find((s) => s.start.id === selected);
  if (selected)
    return (
      <Page
        back
        title={area.title}
        footer={
          entry && !entry.requires ? (
            <Composer
              key={entry.start.id}
              newPage
              area={id}
              starter={entry.start.id}
              initialText={entry.start.say}
            />
          ) : undefined
        }
      >
        <Problem error={problem} retry={refresh} />
        {loading ? (
          <ActivityIndicator />
        ) : entry ? (
          <View style={{ gap: 12, flexGrow: 1, justifyContent: "center" }}>
            <area.icon size={32} color={colors.ink} strokeWidth={1.5} />
            <Label size={22} strong>
              {entry.start.title}
            </Label>
            {entry.requires ? (
              <Card>
                <Label>Connect {entry.requires} to start this work.</Label>
                <Button
                  title="Open connectors"
                  primary
                  onPress={() => router.push("/connectors")}
                />
              </Card>
            ) : (
              <>
                <Label>
                  {entry.start.whole
                    ? "Review the request, then send it to Atlas."
                    : "Finish the request below, then send it to Atlas."}
                </Label>
                {entry.start.acts && (
                  <Label tone="muted">This request involves another app.</Label>
                )}
              </>
            )}
          </View>
        ) : (
          <Label>This starter isn’t available on this profile.</Label>
        )}
      </Page>
    );
  const realized = money.data?.realized.some((f) => f.amount_cents !== 0);
  const figures = (
    realized ? money.data?.realized : money.data?.in_play
  )?.filter((f) => f.amount_cents !== 0);
  return (
    <Page
      back
      title={area.title}
      refresh={online ? refresh : undefined}
      refreshing={work.refreshing}
      footer={<Composer area={id} />}
    >
      <Label tone="muted">{area.detail}</Label>
      <Problem
        error={work.error || chats.error || money.error || campaigns.error}
        retry={refresh}
      />
      {!!figures?.length && (
        <Card>
          {figures.map((f) => (
            <View key={f.book + f.currency}>
              <Label size={14} tone="muted">
                {f.book === "grow" ? "Revenue" : "Savings"} ·{" "}
                {realized ? "This month" : "In play"}
              </Label>
              <Label strong size={22}>
                {(f.amount_cents / 100).toLocaleString(undefined, {
                  style: "currency",
                  currency: f.currency,
                })}
              </Label>
            </View>
          ))}
        </Card>
      )}
      <NeedsList cards={work.waiting.filter((c) => c.area === id)} />
      <TaskList title="Under way" items={jobs} />
      {id === "finance" && <Finances />}
      {id === "sales" && (
        <Card style={{ paddingVertical: 6 }}>
          <Row
            title="Pipeline"
            detail="Deals and lists"
            icon={ChartNoAxesCombined}
            onPress={() => router.push("/pipeline")}
          />
          <Row
            title="People"
            icon={Users}
            onPress={() => router.push("/people")}
          />
        </Card>
      )}
      {id === "operations" && (
        <Card style={{ paddingVertical: 6 }}>
          <Row
            icon={CalendarDays}
            title="Calendar"
            onPress={() => router.push("/calendar")}
          />
          <Row
            icon={ListChecks}
            title="Routines"
            onPress={() => router.push("/routines")}
          />
        </Card>
      )}
      {id === "marketing" && (
        <Row
          icon={FileText}
          title="Documents"
          onPress={() => router.push("/documents")}
        />
      )}
      {!!byArea?.length && (
        <Section title="Campaigns">
          {byArea.map((c) => (
            <Row
              key={c.id}
              title={c.plan.name}
              detail={c.status}
              onPress={() =>
                router.push({ pathname: "/campaign", params: { id: c.id } })
              }
            />
          ))}
        </Section>
      )}
      <Section title="Start something">
        <Problem error={problem} retry={refresh} />
        <Problem error={pin.error} />
        {loading && <ActivityIndicator />}
        {!!starts.length && (
          <Field
            value={search}
            onChangeText={set}
            placeholder="Search starters"
            accessibilityLabel="Search starters"
            clearButtonMode="while-editing"
          />
        )}
        {!loading && !problem && !matches.length && (
          <Label tone="muted">
            {search
              ? "No matching starters."
              : online
                ? "No starters available. Ask Atlas below."
                : "Connect to see available starters."}
          </Label>
        )}
        {matches
          .slice(0, all || search ? undefined : 5)
          .map(({ start, requires }) => (
            <View
              key={start.id}
              style={{ flexDirection: "row", alignItems: "center", gap: 6 }}
            >
              <View style={{ flex: 1 }}>
                <Row
                  title={start.title}
                  detail={
                    requires
                      ? "Needs " + requires
                      : start.pinned
                        ? "Pinned"
                        : undefined
                  }
                  onPress={() =>
                    router.push({
                      pathname: "/area",
                      params: { id, start: start.id },
                    })
                  }
                />
              </View>
              <IconButton
                label={(start.pinned ? "Unpin " : "Pin ") + start.title}
                icon={start.pinned ? PinOff : Pin}
                variant="secondary"
                disabled={!online || pin.isPending}
                onPress={() => pin.mutate(start)}
              />
            </View>
          ))}
        {!search && matches.length > 5 && (
          <Button
            title={
              all ? "Show fewer" : "See all " + matches.length + " starters"
            }
            onPress={() => show(!all)}
          />
        )}
      </Section>
      {!!recent?.length && (
        <Section title="Recent chats">
          {recent.slice(0, 5).map((chat) => (
            <Row
              key={chat.id}
              icon={MessageSquare}
              title={chat.title || "Chat"}
              detail={chat.preview}
              onPress={() => openChat(chat.id)}
            />
          ))}
        </Section>
      )}
    </Page>
  );
}
