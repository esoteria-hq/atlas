import { useState } from "react";
import { ActivityIndicator, View } from "react-native";
import { useQuery } from "@tanstack/react-query";
import { router } from "expo-router";
import {
  Plus,
  CalendarDays,
  Lightbulb,
  Repeat2,
  ChevronDown,
  ChevronUp,
} from "lucide-react-native";
import { useAtlas } from "../src/runtime";
import {
  Page,
  Label,
  IconButton,
  Section,
  Row,
  Problem,
  Card,
  Button,
} from "../src/ui";
import {
  useIdeas,
  useRefresh,
  useRoutines,
  useSuggestions,
} from "../src/routines/api";
import { dateOf, state } from "../src/routines/model";

export default function Routines() {
  const { engine, online } = useAtlas();
  const list = useRoutines();
  const templates = useIdeas();
  const suggestions = useSuggestions();
  const refresh = useRefresh();
  const [mode, show] = useState<"mine" | "ideas" | "week">("mine");
  const [removed, expand] = useState(false);
  const week = useQuery({
    queryKey: ["routines", "week"],
    enabled: online && mode === "week",
    queryFn: () => engine.request("routine.upcoming", { days: 7 }),
  });
  const all = list.data?.routines ?? [];
  const mine = all.filter((r) => !r.built_in && !r.deleted);
  const own = all.filter((r) => r.built_in);
  const deleted = all.filter((r) => r.deleted);
  const go = (params: Record<string, string>) =>
    router.push({ pathname: "/routine", params });
  const add = () => go({ mode: "new" });
  const rows = (items: typeof all) => (
    <Card style={{ paddingVertical: 6, gap: 0 }}>
      {items.map((r) => (
        <Row
          key={r.id}
          title={r.name}
          detail={state(r)}
          icon={r.built_in ? CalendarDays : Repeat2}
          onPress={() => go({ id: r.id })}
        />
      ))}
    </Card>
  );
  const error =
    mode === "mine"
      ? list.error || suggestions.error
      : mode === "ideas"
        ? templates.error
        : week.error;
  return (
    <Page
      back
      title="Routines"
      right={
        <IconButton
          icon={Plus}
          label="New routine"
          disabled={!online}
          onPress={add}
        />
      }
      refresh={() => void refresh()}
      refreshing={list.isRefetching}
      footer={
        <Button
          title="New routine"
          primary
          icon={Plus}
          disabled={!online}
          onPress={add}
        />
      }
    >
      <View style={{ flexDirection: "row", gap: 6 }}>
        {(["mine", "week", "ideas"] as const).map((s) => (
          <Button
            key={s}
            title={
              s === "mine" ? "All" : s === "week" ? "Next 7 days" : "Ideas"
            }
            style={{ flex: 1, paddingHorizontal: 5 }}
            primary={mode === s}
            onPress={() => show(s)}
          />
        ))}
      </View>
      {!online && <Label tone="muted">Reconnect to manage routines.</Label>}
      <Problem error={error} retry={() => void refresh()} />
      {mode === "mine" ? (
        <>
          {list.isLoading && <ActivityIndicator />}
          {list.data && (
            <Section title="Your routines">
              {mine.length ? (
                rows(mine)
              ) : (
                <Card>
                  <Label strong>What should Atlas do regularly?</Label>
                  <Label tone="muted">
                    Describe a task and when to run it. You’ll review the
                    schedule before it starts.
                  </Label>
                </Card>
              )}
            </Section>
          )}
          {!!suggestions.data?.suggestions.length && (
            <Section title="Suggested for you">
              {suggestions.data.suggestions.map((s) => (
                <Card key={s.id}>
                  <Row
                    title={s.name}
                    detail={s.cadence}
                    icon={Lightbulb}
                    onPress={() => go({ suggestion: s.id })}
                  />
                  <Label size={14} tone="muted">
                    {s.evidence}
                  </Label>
                </Card>
              ))}
            </Section>
          )}
          {!!own.length && <Section title="Atlas’s own">{rows(own)}</Section>}
          {!!deleted.length && (
            <>
              <Button
                title={"Deleted · " + deleted.length}
                icon={removed ? ChevronUp : ChevronDown}
                onPress={() => expand(!removed)}
              />
              {removed && rows(deleted)}
            </>
          )}
        </>
      ) : mode === "ideas" ? (
        <>
          {templates.isLoading && <ActivityIndicator />}
          {templates.data?.templates.map((t) => (
            <Card key={t.id}>
              <Label strong>{t.name}</Label>
              <Label tone="secondary">{t.description}</Label>
              {!t.fits && (
                <Label tone="muted" size={14}>
                  Requires {t.needs.join(", ")}.
                </Label>
              )}
              <Button
                title={t.done_by ? "Open routine" : "Review idea"}
                onPress={() =>
                  go(
                    t.done_by
                      ? { id: t.done_by }
                      : t.suggestion
                        ? { suggestion: t.suggestion.id }
                        : { idea: t.id },
                  )
                }
              />
            </Card>
          ))}
        </>
      ) : (
        <>
          {week.isLoading && <ActivityIndicator />}
          {week.data && (
            <>
              <Label tone="muted" size={14}>
                Scheduled runs · {week.data.timezone}
              </Label>
              {week.data.calendar_unread && (
                <Label tone="error">
                  Calendar unavailable. Meeting briefs may be missing.
                </Label>
              )}
              {!week.data.days.length && (
                <Label>No scheduled runs in the next seven days.</Label>
              )}
              {week.data.days.map((day) => (
                <Section key={day.date} title={day.date}>
                  <Card>
                    {day.runs.map((r, i) => (
                      <Row
                        key={i}
                        title={r.name}
                        detail={[
                          dateOf(r.at, week.data?.timezone),
                          r.meeting?.title,
                        ]
                          .filter(Boolean)
                          .join(" · ")}
                        onPress={() => go({ id: r.routine_id })}
                      />
                    ))}
                  </Card>
                </Section>
              ))}
            </>
          )}
        </>
      )}
    </Page>
  );
}
