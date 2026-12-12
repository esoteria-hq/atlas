import { useState } from "react";
import {
  useInfiniteQuery,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import { View } from "react-native";
import {
  Circle,
  Check,
  Pause,
  AlertCircle,
  RotateCw,
  Minus,
} from "lucide-react-native";
import type {
  TaskView,
  TaskStepView,
  TaskTodoStatus,
  TaskResolveOutcome,
} from "../../../desktop/src/contract/generated";
import { ongoing } from "./model";
import { answerOf } from "../engine";
import { useAtlas } from "../runtime";
import { useColors } from "../theme";
import { Card, Button, Field, Label, Problem, Row, Section } from "../ui";

function CheckOutcome({ task, step }: { task: TaskView; step: TaskStepView }) {
  const { engine, online } = useAtlas();
  const queries = useQueryClient();
  const [selected, set] = useState<TaskResolveOutcome>();
  const [note, change] = useState("");
  const check = useMutation({
    mutationFn: async (outcome: TaskResolveOutcome) => {
      const result = answerOf(
        await engine.once("task.resolve", {
          task_id: task.id,
          call_id: step.call_id,
          outcome,
          receipt:
            note.trim() ||
            (outcome === "completed"
              ? "Checked by hand: it went through."
              : "Checked by hand: it didn't go through."),
        }),
      );
      if (!result.accepted)
        throw new Error("This step changed. Refresh the task to check it.");
    },
    onSettled: () => queries.invalidateQueries({ queryKey: ["chats"] }),
  });
  return (
    <Card>
      <Label strong>Did this go through?</Label>
      <Label>{step.doing}</Label>
      <Label tone="muted" size={14}>
        Check in the app first. Atlas couldn’t confirm the outcome.
      </Label>
      <Button
        primary={selected === "completed"}
        title="Yes, it went through"
        disabled={check.isPending}
        onPress={() => set("completed")}
      />
      <Button
        primary={selected === "failed"}
        title="No, it didn’t"
        disabled={check.isPending}
        onPress={() => set("failed")}
      />
      <Field
        editable={!check.isPending}
        multiline
        maxLength={4000}
        value={note}
        onChangeText={change}
        placeholder="What you saw (optional)"
        accessibilityLabel="What you saw"
      />
      <Problem error={check.error} />
      <Button
        title="Confirm"
        primary
        disabled={!online || !selected}
        busy={check.isPending}
        onPress={() => selected && check.mutate(selected)}
      />
    </Card>
  );
}
const todoIcons: Record<TaskTodoStatus, typeof Check> = {
  pending: Circle,
  in_progress: RotateCw,
  completed: Check,
  blocked: Pause,
  cancelled: Minus,
};

export function Checklist({ task }: { task: TaskView }) {
  const { engine, online } = useAtlas();
  const c = useColors();
  const first = task.todos;
  const pages = useInfiniteQuery({
    queryKey: ["tasks", "todo", task.id, first?.revision],
    enabled: false,
    initialPageParam: first?.next_offset ?? 0,
    queryFn: ({ pageParam }) =>
      engine.request("task.todos", { task_id: task.id, offset: pageParam }),
    getNextPageParam: (previous) => previous.next_offset,
  });
  if (!first?.total) return null;
  const done = first.counts.completed ?? 0;
  const more = pages.data ? pages.hasNextPage : first.next_offset !== null;
  return (
    <Section title={"Checklist · " + done + " of " + first.total}>
      <Card>
        <View
          accessibilityRole="progressbar"
          accessibilityValue={{ min: 0, max: first.total, now: done }}
          style={{ height: 4, backgroundColor: c.fill, borderRadius: 4 }}
        >
          <View
            style={{
              backgroundColor: c.ink,
              height: 4,
              width: ((done / first.total) * 100 + "%") as `${number}%`,
              borderRadius: 4,
            }}
          />
        </View>
        {[
          ...first.items,
          ...(pages.data?.pages.flatMap((p) => p.items) ?? []),
        ].map((item) => (
          <Row
            key={item.id}
            icon={
              !ongoing(task) && item.status === "in_progress"
                ? Pause
                : todoIcons[item.status]
            }
            title={item.text}
            detail={[
              !ongoing(task) && item.status === "in_progress"
                ? "Unfinished"
                : item.status.replace("_", " "),
              item.note,
            ]
              .filter(Boolean)
              .join(" · ")}
          />
        ))}
        <Problem error={pages.error} />
        {more && (
          <Button
            title="Show more"
            disabled={!online}
            busy={pages.isFetchingNextPage}
            onPress={() => void pages.fetchNextPage()}
          />
        )}
      </Card>
    </Section>
  );
}

export function Steps({ task }: { task: TaskView }) {
  const [all, set] = useState(false);
  const steps = task.steps ?? [];
  const recorded = steps.filter((s) => s.status !== "uncertain");
  return (
    <>
      {steps
        .filter((s) => s.status === "uncertain")
        .map((s) => (
          <CheckOutcome key={s.call_id} step={s} task={task} />
        ))}
      {!!recorded.length && (
        <Section title="Steps">
          <View>
            {recorded.slice(all ? 0 : -6).map((step) => (
              <Row
                key={step.call_id}
                icon={
                  step.status === "completed"
                    ? Check
                    : task.status === "failed"
                      ? AlertCircle
                      : RotateCw
                }
                title={step.status === "completed" ? step.did : step.doing}
                detail={step.summary}
              />
            ))}
          </View>
          {recorded.length > 6 && (
            <Button
              title={all ? "Show fewer" : "Show earlier steps"}
              onPress={() => set(!all)}
            />
          )}
        </Section>
      )}
    </>
  );
}
