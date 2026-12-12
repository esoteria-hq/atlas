import { useState } from "react";
import { Switch, View } from "react-native";
import { router } from "expo-router";
import { useMutation } from "@tanstack/react-query";
import type {
  RoutineView,
  RoutineTemplateView,
  RoutineSuggestionView,
  RoutineTrigger,
} from "../../../desktop/src/contract/generated";
import { useAtlas } from "../runtime";
import { answerOf } from "../engine";
import { Button, Card, Field, Label, Page, Problem, Row, Section } from "../ui";
import { wallTime } from "../day/time";
import { useRefresh } from "./api";
import { change, description, fromReading, timed, type Draft } from "./model";

export function Editor({
  routine,
  template,
  suggestion,
}: {
  routine?: RoutineView;
  template?: RoutineTemplateView;
  suggestion?: RoutineSuggestionView;
}) {
  const { engine, online } = useAtlas();
  const refresh = useRefresh();
  const [original] = useState(routine);
  const [sentence, write] = useState("");
  const [name, title] = useState(
    original?.name ?? template?.name ?? suggestion?.name ?? "",
  );
  const [words, type] = useState("");
  const [manual, setManual] = useState(false);
  const [repeat, cycle] = useState<"once" | "daily" | "weekdays" | "weekly">(
    "weekdays",
  );
  const [time, at] = useState("09:00");
  const [weekday, on] = useState(1);
  const [day, date] = useState("");
  const [keep, preserve] = useState(false);
  const [draft, setDraft] = useState<Draft | undefined>(() => {
    if (original?.trigger)
      return {
        name: original.name,
        description: original.description ?? "",
        task: original.instruction,
        trigger: original.trigger,
        ends: original.ends_at,
      };
    const schedule = template?.schedule ?? suggestion?.schedule;
    const task = template?.instruction ?? suggestion?.instruction;
    if (schedule && task)
      return {
        name,
        description: template?.description ?? suggestion?.what ?? "",
        task,
        trigger: { kind: "schedule", cron: schedule },
      };
    return undefined;
  });
  const [review, check] = useState(!!draft);
  const read = useMutation({
    mutationFn: async () =>
      fromReading(
        await engine.request("routine.read", {
          sentence: sentence.trim(),
          routine_id: original?.id,
        }),
      ),
    onSuccess: (d) => {
      setDraft(d);
      title(d.name);
      check(true);
    },
  });
  const save = useMutation({
    mutationFn: async () => {
      if (!draft) throw new Error("Review your routine first.");
      const params = change({ ...draft, name }, original, keep);
      const result = suggestion
        ? await engine
            .once("routine.suggestion_add", {
              suggestion_id: suggestion.id,
              name: params.name,
              description: params.description,
              instruction: params.instruction,
              trigger: params.trigger,
            })
            .then(answerOf)
        : await engine.once("routine.save", params).then(answerOf);
      return result.routine;
    },
    onSuccess: (r) => {
      void refresh();
      router.replace({ pathname: "/routine", params: { id: r.id } });
    },
  });
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const once = wallTime(day, time);
  const chosen: RoutineTrigger | null =
    repeat === "once"
      ? once && once.getTime() > Date.now()
        ? { kind: "once", at: once.getTime() / 1000, timezone: zone }
        : null
      : timed(time, repeat, zone, weekday);
  const manualDraft = () => {
    if (!chosen) return;
    setDraft({
      name,
      task: words,
      description: words.trim().slice(0, 600),
      trigger: chosen,
    });
    check(true);
  };
  return (
    <Page
      back
      title={original ? "Edit routine" : "New routine"}
      footer={
        <>
          <Problem error={save.error || read.error} />
          {review ? (
            <View style={{ flexDirection: "row", gap: 8 }}>
              <Button
                title="Edit"
                disabled={save.isPending}
                onPress={() => {
                  save.reset();
                  check(false);
                }}
              />
              <Button
                primary
                style={{ flex: 1 }}
                title={original ? "Save changes" : "Create routine"}
                disabled={!online || !name.trim()}
                busy={save.isPending}
                onPress={() => save.mutate()}
              />
            </View>
          ) : (
            <Button
              primary
              title="Review routine"
              disabled={
                !online ||
                (manual
                  ? !chosen || !words.trim() || !name.trim()
                  : !sentence.trim())
              }
              busy={read.isPending}
              onPress={() => (manual ? manualDraft() : read.mutate())}
            />
          )}
        </>
      }
    >
      {review && draft ? (
        <>
          <Label strong size={22}>
            Review routine
          </Label>
          <Field
            accessibilityLabel="Routine name"
            value={name}
            onChangeText={title}
            maxLength={80}
          />
          <Card>
            <Label strong>What Atlas will do</Label>
            <Label>
              {draft.description || "Follow the saved instructions."}
            </Label>
            <Label strong>When</Label>
            <Label>{draft.when || description(draft.trigger)}</Label>
            {!!draft.ends && (
              <Label tone="muted">
                Ends {new Date(draft.ends * 1000).toLocaleDateString()}
              </Label>
            )}
          </Card>
          {original && (
            <Row
              title="Keep remembered progress"
              detail="Available when the watched sources stay the same."
              end={
                <Switch
                  accessibilityLabel="Keep remembered progress"
                  value={keep}
                  onValueChange={preserve}
                />
              }
            />
          )}
          <Label tone="muted" size={14}>
            {original && !original.enabled
              ? "This routine will stay paused."
              : "Atlas will run this automatically. Actions that need approval still come to Needs you."}
          </Label>
        </>
      ) : (
        <>
          {draft && (
            <Card>
              <Label strong>{draft.name}</Label>
              <Label>{draft.description}</Label>
              <Label tone="muted">{description(draft.trigger)}</Label>
            </Card>
          )}
          {!original && !template && !suggestion && (
            <View style={{ flexDirection: "row", gap: 10 }}>
              <Button
                title="Describe it"
                style={{ flex: 1 }}
                primary={!manual}
                onPress={() => setManual(false)}
              />
              <Button
                title="Set schedule"
                style={{ flex: 1 }}
                primary={manual}
                onPress={() => setManual(true)}
              />
            </View>
          )}
          {!manual ? (
            <>
              <Label strong size={20}>
                {draft ? "What should change?" : "What should Atlas do?"}
              </Label>
              {draft && !original && (
                <Label tone="muted">
                  Describe the full task and schedule you want instead.
                </Label>
              )}
              <Field
                multiline
                accessibilityLabel="Routine description"
                style={{ minHeight: 126, textAlignVertical: "top" }}
                value={sentence}
                onChangeText={write}
                maxLength={6000}
                placeholder={
                  original
                    ? "Move this to Monday at 9 am"
                    : "Every Friday at 4 pm, summarize my open tasks."
                }
              />
              <Label tone="muted">
                Use a time, a one-off date, or an event like a new email. Review
                what Atlas understood before saving.
              </Label>
            </>
          ) : (
            <>
              <Field
                placeholder="Name"
                accessibilityLabel="Routine name"
                maxLength={80}
                value={name}
                onChangeText={title}
              />
              <Field
                placeholder="What should Atlas do?"
                accessibilityLabel="Task"
                multiline
                maxLength={6000}
                value={words}
                onChangeText={type}
                style={{ minHeight: 92, textAlignVertical: "top" }}
              />
              <Section title="When to run">
                <View
                  style={{ flexDirection: "row", gap: 7, flexWrap: "wrap" }}
                >
                  {(["daily", "weekdays", "weekly", "once"] as const).map(
                    (d) => (
                      <Button
                        key={d}
                        title={d.charAt(0).toUpperCase() + d.slice(1)}
                        primary={repeat === d}
                        onPress={() => cycle(d)}
                      />
                    ),
                  )}
                </View>
                {repeat === "weekly" && (
                  <View
                    style={{ flexDirection: "row", gap: 7, flexWrap: "wrap" }}
                  >
                    {["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].map(
                      (d, i) => (
                        <Button
                          key={d}
                          title={d}
                          primary={weekday === i}
                          onPress={() => on(i)}
                        />
                      ),
                    )}
                  </View>
                )}
                {repeat === "once" && (
                  <Field
                    value={day}
                    onChangeText={date}
                    accessibilityLabel="Date"
                    placeholder="YYYY-MM-DD"
                  />
                )}
                <Field
                  value={time}
                  onChangeText={at}
                  accessibilityLabel="Time"
                  maxLength={5}
                  placeholder="HH:MM"
                />
                <Label tone="muted">
                  {chosen
                    ? description(chosen)
                    : "Choose a valid future time in " + zone + "."}
                </Label>
              </Section>
            </>
          )}
        </>
      )}
    </Page>
  );
}
