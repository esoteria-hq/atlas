import { Brief } from "../src/routines/Brief";
import { useState, useEffect } from "react";
import { ActivityIndicator, Switch, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Play, Trash2 } from "lucide-react-native";
import type {
  RoutineView,
  RoutineSuggestionView,
  TaskView,
} from "../../desktop/src/contract/generated";
import { answerOf } from "../src/engine";
import { useAtlas } from "../src/runtime";
import {
  Button,
  Card,
  Capsule,
  Field,
  Label,
  Page,
  Problem,
  Row,
  Section,
} from "../src/ui";
import {
  useIdeas,
  useRefresh,
  useRoutines,
  useSuggestions,
} from "../src/routines/api";
import { dateOf, description, does, state } from "../src/routines/model";
import { Editor } from "../src/routines/Editor";

export default function Routine() {
  const { id, mode, idea, suggestion } = useLocalSearchParams<{
    id?: string;
    mode?: string;
    idea?: string;
    suggestion?: string;
  }>();
  if (mode === "new") return <Editor />;
  return id ? (
    <Saved key={id} id={id} edit={mode === "edit"} />
  ) : (
    <Idea idea={idea} suggestion={suggestion} edit={mode === "edit"} />
  );
}

function Saved({ id, edit }: { id: string; edit: boolean }) {
  const list = useRoutines();
  const saved = list.data?.routines.find((r) => r.id === id);
  if (!saved)
    return (
      <Page back title="Routine">
        <Problem error={list.error} retry={() => void list.refetch()} />
        {list.isLoading ? (
          <ActivityIndicator />
        ) : (
          <Label>This routine isn’t available.</Label>
        )}
      </Page>
    );
  if (edit && !saved.built_in && !saved.deleted)
    return <Editor routine={saved} />;
  return <Detail r={saved} />;
}

function Idea({
  idea,
  suggestion,
  edit,
}: {
  idea?: string;
  suggestion?: string;
  edit: boolean;
}) {
  const ideas = useIdeas();
  const suggestions = useSuggestions();
  const refresh = useRefresh();
  const template = ideas.data?.templates.find((t) => t.id === idea);
  const s =
    suggestions.data?.suggestions.find((t) => t.id === suggestion) ??
    ideas.data?.templates.find((t) => t.suggestion?.id === suggestion)
      ?.suggestion;
  if (s)
    return edit && !s.turns_on ? (
      <Editor suggestion={s} />
    ) : (
      <Suggested item={s} />
    );
  if (template?.fits) return <Editor template={template} />;
  return (
    <Page back title="Routine idea">
      <Problem
        error={ideas.error || suggestions.error}
        retry={() => void refresh()}
      />
      {template ? (
        <Card>
          <Label strong>{template.name}</Label>
          <Label>{template.description}</Label>
          <Label>
            Connect {template.needs.join(", ")} on your computer to use this
            idea.
          </Label>
        </Card>
      ) : ideas.isLoading || suggestions.isLoading ? (
        <ActivityIndicator />
      ) : (
        <Label>This suggestion is no longer available.</Label>
      )}
    </Page>
  );
}

function Suggested({ item: s }: { item: RoutineSuggestionView }) {
  const { engine, online } = useAtlas();
  const refresh = useRefresh();
  const [dismissed, hide] = useState(false);
  const queryClient = useQueryClient();
  useEffect(
    () => () => {
      void queryClient.invalidateQueries({
        queryKey: ["routines", "suggestions"],
      });
    },
    [queryClient],
  );
  const change = useMutation({
    mutationFn: async (add: boolean) => {
      const params = { suggestion_id: s.id };
      if (add)
        return (
          await engine.once("routine.suggestion_add", params).then(answerOf)
        ).routine;
      const result = await engine
        .once(
          dismissed
            ? "routine.suggestion_restore"
            : "routine.suggestion_dismiss",
          params,
        )
        .then(answerOf);
      if (!result.accepted)
        throw new Error("This suggestion has changed. Open Routines again.");
      hide(!dismissed);
    },
    onSuccess: (r) => {
      if (r) {
        void refresh();
        router.replace({ pathname: "/routine", params: { id: r.id } });
      }
    },
  });
  if (dismissed)
    return (
      <Page back title="Suggestion">
        <Label>Suggestion dismissed.</Label>
        <Button
          title="Undo"
          busy={change.isPending}
          onPress={() => change.mutate(false)}
        />
        <Button
          title="Done"
          onPress={() => {
            void refresh();
            router.back();
          }}
        />
        <Problem error={change.error} />
      </Page>
    );
  return (
    <Page back title="Suggested routine">
      <Label strong size={23}>
        {s.name}
      </Label>
      <Card>
        <Label>{s.what}</Label>
        <Label tone="muted">{s.cadence}</Label>
      </Card>
      <Section title="Why Atlas suggests this">
        <Label>{s.evidence}</Label>
      </Section>
      <Problem error={change.error} />
      <Button
        primary
        title={s.turns_on ? "Turn on" : "Add routine"}
        busy={change.isPending}
        disabled={!online}
        onPress={() => change.mutate(true)}
      />
      {!s.turns_on && s.instruction && s.schedule && (
        <Button
          title="Adjust routine"
          onPress={() =>
            router.push({
              pathname: "/routine",
              params: { suggestion: s.id, mode: "edit" },
            })
          }
        />
      )}
      <Button
        title="Dismiss"
        disabled={!online || change.isPending}
        onPress={() => change.mutate(false)}
      />
    </Page>
  );
}

type Action =
  | "enable"
  | "pause"
  | "run"
  | "dry"
  | "delete"
  | "restore"
  | "memory"
  | "end"
  | "fix";
function Detail({ r }: { r: RoutineView }) {
  const { online, engine } = useAtlas();
  const refresh = useRefresh();
  const [ask, confirm] = useState<Action | null>(null);
  const [answer, set] = useState("");
  const changed = useMutation({
    mutationFn: async (action: Action) => {
      const params = { routine_id: r.id };
      if (action === "run" || action === "dry") {
        const run = await engine
          .once("routine.run", { ...params, dry_run: action === "dry" })
          .then(answerOf);
        return (
          run.said ||
          {
            started: "Started.",
            running: "Already running.",
            attached: "Following this run.",
            off: "Turn this routine on first.",
            saturated: "Atlas is busy. Try again shortly.",
            deduplicated: "This run already started.",
            nothing: "Nothing to run on right now.",
          }[run.status]
        );
      }
      const result = await (
        action === "fix"
          ? engine.once("routine.fix", {
              ...params,
              answer: answer.trim() || null,
            })
          : action === "pause" || action === "enable"
            ? engine.once("routine.set", {
                ...params,
                enabled: action === "enable",
              })
            : engine.once(
                action === "delete"
                  ? "routine.delete"
                  : action === "restore"
                    ? "routine.restore"
                    : action === "memory"
                      ? "routine.reset_memory"
                      : "routine.stop",
                params,
              )
      ).then(answerOf);
      if (!result.accepted)
        throw new Error(
          "Atlas couldn’t make that change. Refresh and try again.",
        );
      return action === "memory" ? "Remembered progress cleared." : null;
    },
    onSuccess: async () => {
      confirm(null);
      await refresh();
    },
  });
  const locked = !online || changed.isPending;
  const running = r.runs?.some((t) => t.status === "running");
  return (
    <Page back title="Routine" refresh={() => void refresh()}>
      <Label strong size={24}>
        {r.name}
      </Label>
      {running && <Capsule title="Running now" />}
      <Card>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
          <View style={{ flex: 1, gap: 3 }}>
            <Label strong>{state(r)}</Label>
            {state(r) !== (r.cadence || description(r.trigger)) && (
              <Label size={14} tone="muted">
                {r.cadence || description(r.trigger)}
              </Label>
            )}
          </View>
          {!r.deleted && !r.ended && (
            <Switch
              accessibilityLabel="Routine active"
              disabled={locked}
              value={r.enabled}
              onValueChange={(v) => changed.mutate(v ? "enable" : "pause")}
            />
          )}
        </View>
        {!!does(r) && <Label tone="secondary">{does(r)}</Label>}
        {!!r.ends_at && (
          <Label tone="muted" size={14}>
            Ends {dateOf(r.ends_at)}
          </Label>
        )}
      </Card>
      <Problem error={changed.error} />
      {!!changed.data && (
        <Label accessibilityRole="alert">{changed.data}</Label>
      )}
      {r.deleted ? (
        <Button
          title="Restore routine"
          primary
          disabled={locked}
          onPress={() => changed.mutate("restore")}
        />
      ) : (
        <>
          {r.stuck && (
            <Card>
              <Label strong>Needs attention</Label>
              <Label>{r.stuck.reason}</Label>
              {r.stuck.fix === "answer" && (
                <Field
                  value={answer}
                  onChangeText={set}
                  placeholder={r.stuck.question || "Answer"}
                />
              )}
              {r.stuck.fix === "connect" || r.stuck.fix === "take_over" ? (
                <Label tone="muted">
                  {r.stuck.connector
                    ? "Reconnect " + r.stuck.connector
                    : "Take over"}{" "}
                  in Atlas on your computer.
                </Label>
              ) : (
                <Button
                  title="Try again"
                  disabled={
                    locked || (r.stuck.fix === "answer" && !answer.trim())
                  }
                  onPress={() => changed.mutate("fix")}
                />
              )}
            </Card>
          )}
          {!r.ended && (
            <View style={{ flexDirection: "row", gap: 8 }}>
              <Button
                style={{ flex: 1 }}
                primary
                icon={Play}
                title="Run now"
                disabled={locked || !r.enabled || running}
                onPress={() => changed.mutate("run")}
              />
              {!r.built_in && (
                <Button
                  title="Edit"
                  icon={Pencil}
                  disabled={locked}
                  onPress={() =>
                    router.push({
                      pathname: "/routine",
                      params: { id: r.id, mode: "edit" },
                    })
                  }
                />
              )}
            </View>
          )}
          {!r.built_in && !r.ended && (
            <Button
              title="Test run"
              disabled={locked || running}
              onPress={() => changed.mutate("dry")}
            />
          )}
        </>
      )}
      {r.built_in && r.id.startsWith("brief:") && <Brief id={r.id} />}
      {!!r.runs?.length && (
        <Section title="Run history">
          {r.runs.map((task) => (
            <Run key={task.id} r={r} task={task} />
          ))}
        </Section>
      )}
      {r.skipped?.map((s) => (
        <Row key={s.at} title={"Skipped · " + dateOf(s.at)} detail={s.reason} />
      ))}
      {!r.deleted && !r.built_in && (
        <>
          {!!r.memory?.previous_result && (
            <Section title="Remembered progress">
              <Label selectable>{r.memory.previous_result}</Label>
              <Button
                title="Clear progress"
                disabled={locked}
                onPress={() => confirm("memory")}
              />
            </Section>
          )}
          {!!r.automation && !r.ended && (
            <Button
              title="End goal"
              disabled={locked}
              onPress={() => confirm("end")}
            />
          )}
          <Button
            title="Delete routine"
            destructive
            icon={Trash2}
            disabled={locked}
            onPress={() => confirm("delete")}
          />
          {ask && (
            <Card>
              <Label>
                {ask === "memory"
                  ? "Clear this routine’s remembered progress?"
                  : ask === "end"
                    ? "Stop this goal and its future work?"
                    : "Remove this routine and stop future runs?"}
              </Label>
              <Button
                destructive
                title="Confirm"
                disabled={locked}
                onPress={() => changed.mutate(ask)}
              />
              <Button title="Cancel" onPress={() => confirm(null)} />
            </Card>
          )}
        </>
      )}
    </Page>
  );
}

function Run({ r, task: t }: { r: RoutineView; task: TaskView }) {
  const { engine, online } = useAtlas();
  const refresh = useRefresh();
  const [open, expand] = useState(false);
  const preview = r.run_words?.[t.id];
  const read = useQuery({
    queryKey: ["routines", "words", r.id, t.id],
    enabled: online && open,
    queryFn: () =>
      engine.request("routine.run_words", { routine_id: r.id, task_id: t.id }),
  });
  const stop = useMutation({
    mutationFn: () =>
      engine.once("task.stop", { task_id: t.id }).then(answerOf),
    onSuccess: () => refresh(),
  });
  const active = ["ready", "waiting", "running"].includes(t.status);
  return (
    <Card>
      <Row
        title={preview?.heading || dateOf(t.created_at)}
        detail={
          t.status + (preview?.heading ? " · " + dateOf(t.created_at) : "")
        }
        onPress={() => expand(!open)}
      />
      {open && (
        <>
          <Problem error={read.error || stop.error} />
          <Label selectable>
            {read.data?.words.text ||
              preview?.text ||
              t.result ||
              t.status_line ||
              "No result yet."}
          </Label>
          {!!t.session_id && (
            <Button
              title="Open chat"
              onPress={() =>
                router.push({ pathname: "/chat", params: { id: t.session_id } })
              }
            />
          )}
          {active && (
            <Button
              title="Stop run"
              disabled={!online}
              busy={stop.isPending}
              onPress={() => stop.mutate()}
            />
          )}
        </>
      )}
    </Card>
  );
}
