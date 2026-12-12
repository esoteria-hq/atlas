import { useState } from "react";
import { ActivityIndicator, Pressable, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import {
  CalendarDays,
  Check,
  ChevronDown,
  ChevronRight,
  Mic,
  Plus,
} from "lucide-react-native";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useAtlas } from "../src/runtime";
import { useColors } from "../src/theme";
import {
  Button,
  Card,
  IconButton,
  Label,
  Page,
  Problem,
  Row,
  Section,
} from "../src/ui";
import { Invite } from "../src/day/Invite";
import { Week } from "../src/day/Week";
import {
  clock,
  dateLabel,
  dayKey,
  meetingName,
  meetingRoute,
  onDay,
  shift,
  wallTime,
  windowFor,
} from "../src/day/time";

export default function Calendar() {
  const { date, mode } = useLocalSearchParams<{
    date?: string;
    mode?: string;
  }>();
  const [day, setDay] = useState(
    () => wallTime(date ?? "", "00:00") ?? new Date(),
  );
  const [showAccounts, show] = useState(false);
  const { engine, online } = useAtlas();
  const c = useColors();
  const queries = useQueryClient();
  const first = new Date(day.getFullYear(), day.getMonth(), 1);
  const range = windowFor(shift(first, -7), 49);
  const calendar = useQuery({
    queryKey: ["calendar", range.start],
    enabled: online,
    meta: { cache: true },
    queryFn: () => engine.request("calendar.list", range),
  });
  const choose = useMutation({
    mutationFn: (id: string) =>
      engine.once("calendar.select", { connection_id: id }),
    onSuccess: async () => {
      await queries.invalidateQueries({ queryKey: ["calendar"] });
      show(false);
    },
  });
  const data = calendar.data;
  const selected = data?.accounts.find((a) => a.id === data.connection_id);
  const meetings =
    data?.meetings
      .filter((m) => onDay(m, day))
      .sort(
        (a, b) =>
          Number(!!b.all_day) - Number(!!a.all_day) ||
          Date.parse(a.start) - Date.parse(b.start),
      ) ?? [];
  const connected = data?.calendar === "connected";
  if (mode === "new" && connected)
    return (
      <Invite
        date={day}
        accounts={data.accounts}
        selected={data.connection_id}
      />
    );
  const add = () =>
    router.push({
      pathname: "/calendar",
      params: { date: dayKey(day), mode: "new" },
    });
  return (
    <Page
      back
      title="Calendar"
      right={
        <IconButton
          label="New meeting"
          icon={Plus}
          disabled={!connected || !online}
          onPress={add}
        />
      }
      refresh={online ? () => void calendar.refetch() : undefined}
      refreshing={calendar.isRefetching}
      footer={
        <View style={{ flexDirection: "row", gap: 10 }}>
          <Button
            title="Record"
            icon={Mic}
            onPress={() => router.push("/meeting?mode=record")}
            disabled={!online}
            style={{ flex: 1 }}
          />
          <Button
            title="New meeting"
            icon={Plus}
            onPress={add}
            disabled={!connected || !online}
            primary
            style={{ flex: 1.55 }}
          />
        </View>
      }
    >
      <Week day={day} change={setDay} events={data?.meetings} />
      {!!data?.accounts.length && (
        <View>
          <Pressable
            accessibilityRole="button"
            accessibilityState={{ expanded: showAccounts }}
            onPress={() => show(!showAccounts)}
            style={{
              flexDirection: "row",
              minHeight: 44,
              gap: 9,
              alignItems: "center",
              backgroundColor: c.fill,
              paddingHorizontal: 13,
              borderRadius: 14,
            }}
          >
            <CalendarDays size={17} color={c.secondary} />
            <Label
              size={14}
              tone="secondary"
              style={{ flex: 1 }}
              numberOfLines={1}
            >
              {selected?.address || "Calendar accounts"}
            </Label>
            <ChevronDown size={16} color={c.muted} />
          </Pressable>
          {showAccounts && (
            <Card>
              <Label size={14} tone="muted">
                Choose your default calendar across Atlas.
              </Label>
              {data.accounts.map((a) => (
                <Row
                  key={a.id}
                  title={a.address}
                  detail={a.provider}
                  onPress={
                    online && !choose.isPending
                      ? () => choose.mutate(a.id)
                      : undefined
                  }
                  end={
                    selected?.id === a.id ? (
                      <Check color={c.ink} size={18} />
                    ) : undefined
                  }
                />
              ))}
              {choose.isPending && <ActivityIndicator />}
              <Problem error={choose.error} />
            </Card>
          )}
        </View>
      )}
      <Problem error={calendar.error} retry={() => void calendar.refetch()} />
      {!online && (
        <Label tone="muted">
          Offline · Showing saved meetings where available.
        </Label>
      )}
      {!!data?.incomplete && (
        <Label tone="error">
          {data.calendar_problem || "Some calendars couldn’t load."}
        </Label>
      )}
      {calendar.isLoading && <ActivityIndicator />}
      {data && !connected && (
        <Card>
          <Label strong>No calendar connected</Label>
          <Label tone="muted">
            Connect Google Calendar or Outlook in Atlas on your computer. Your
            recordings still appear here.
          </Label>
        </Card>
      )}
      {data && (
        <Section
          title={
            (dayKey(new Date()) === dayKey(day) ? "Today · " : "") +
            dateLabel(day)
          }
        >
          {connected && !meetings.length && (
            <Label tone="muted">
              {data.incomplete
                ? "No events on the calendars Atlas could read."
                : "Nothing scheduled."}
            </Label>
          )}
          {meetings.map((m) => (
            <Pressable
              key={m.id}
              accessibilityRole="button"
              onPress={() => router.push(meetingRoute(m))}
              style={{
                flexDirection: "row",
                gap: 12,
                alignItems: "flex-start",
              }}
            >
              <Label
                size={14}
                tone="muted"
                style={{ width: 70, paddingTop: 12 }}
              >
                {m.all_day ? "All day" : clock(m.start)}
              </Label>
              <View
                style={{
                  flex: 1,
                  backgroundColor: c.fill,
                  padding: 13,
                  gap: 4,
                  borderLeftWidth: 2,
                  borderLeftColor: m.declined ? c.line : c.ink,
                  borderTopRightRadius: 12,
                  borderBottomRightRadius: 12,
                }}
              >
                <View
                  style={{ flexDirection: "row", gap: 4, alignItems: "center" }}
                >
                  <Label strong style={{ flex: 1 }}>
                    {meetingName(m)}
                  </Label>
                  <ChevronRight size={17} color={c.muted} />
                </View>
                <Label size={14} tone="muted">
                  {[
                    m.all_day
                      ? "All day"
                      : Math.round(
                          (Date.parse(m.end) - Date.parse(m.start)) / 60000,
                        ) + " min",
                    m.declined
                      ? "Declined"
                      : m.write_up_id
                        ? "Write-up ready"
                        : m.transcript_state === "ready"
                          ? "Transcript ready"
                          : m.brief_id
                            ? "Brief ready"
                            : m.location,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </Label>
              </View>
            </Pressable>
          ))}
        </Section>
      )}
    </Page>
  );
}
