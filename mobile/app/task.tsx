import { useState } from "react";
import { ActivityIndicator, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Monitor,
  Users,
  Square,
  MessageSquare,
  Play,
  Megaphone,
} from "lucide-react-native";
import { useAtlas } from "../src/runtime";
import { answerOf } from "../src/engine";
import { useApprovals } from "../src/decisions";
import { Question } from "../src/chat/question";
import {
  Button,
  Card,
  Capsule,
  Label,
  Page,
  Problem,
  Row,
  Section,
} from "../src/ui";
import { openTask, openChat, NeedsList } from "../src/work";
import { ongoing, taskAction, taskStatus } from "../src/work/model";
import { Checklist, Steps } from "../src/work/progress";

export default function TaskRoute() {
  const { id } = useLocalSearchParams<{ id: string }>();
  return <Task key={id} id={id} />;
}
function Task({ id }: { id: string }) {
  const { online, engine } = useAtlas();
  const queries = useQueryClient();
  const [confirm, set] = useState(false);
  const approvals = useApprovals();
  const read = useQuery({
    queryKey: ["chats", "task-detail", id],
    enabled: online && !!id,
    queryFn: async () =>
      (await engine.request("task.list", { task_id: id })).tasks,
    refetchInterval: (query) =>
      query.state.data?.some(ongoing) ? 4000 : false,
  });
  const task = read.data?.find((t) => t.id === id);
  const helpers = read.data?.filter((t) => t.id !== id && !t.superseded) ?? [];
  const refresh = () => {
    void read.refetch();
    void approvals.refetch();
  };
  const action = useMutation({
    mutationFn: async (method: "task.stop" | "task.continue") => {
      const result = answerOf(await engine.once(method, { task_id: id }));
      if (!result.accepted)
        throw new Error("This task has changed. Check its latest status.");
      set(false);
    },
    onSettled: () => queries.invalidateQueries({ queryKey: ["chats"] }),
  });
  if (!task)
    return (
      <Page back title="Task details">
        {read.isLoading ? (
          <ActivityIndicator />
        ) : read.error ? (
          <Problem error={read.error} retry={refresh} />
        ) : (
          <Label>
            {online
              ? "This task is no longer available."
              : "Reconnect to see this task."}
          </Label>
        )}
      </Page>
    );
  const busy = action.isPending;
  const prompt = taskAction(task);
  const running = ongoing(task);
  const canStop = running && !task.stop_requested && !task.superseded;
  const status = taskStatus(task);
  const handovers = [task, ...helpers].filter((t) => t.human_control);
  const open = () => openChat(task.session_id);
  return (
    <Page
      back
      title="Task details"
      refresh={online ? refresh : undefined}
      refreshing={read.isRefetching}
      footer={
        <View style={{ gap: 10 }}>
          <Problem error={action.error} />
          {confirm && canStop ? (
            <Card>
              <Label strong>Stop this task?</Label>
              <Label tone="muted">
                Atlas will stop working on it and its helpers. Completed steps
                stay in the chat.
              </Label>
              <View style={{ flexDirection: "row", gap: 8 }}>
                <Button
                  title="Keep working"
                  style={{ flex: 1 }}
                  disabled={busy}
                  onPress={() => set(false)}
                />
                <Button
                  title="Stop task"
                  destructive
                  style={{ flex: 1 }}
                  busy={busy}
                  disabled={!online}
                  onPress={() => action.mutate("task.stop")}
                />
              </View>
            </Card>
          ) : (
            <>
              {prompt && !task.superseded && (
                <Button
                  title={prompt}
                  icon={Play}
                  busy={busy}
                  disabled={!online}
                  onPress={() => action.mutate("task.continue")}
                />
              )}
              <View style={{ flexDirection: "row", gap: 8 }}>
                {canStop && (
                  <Button
                    title="Stop"
                    icon={Square}
                    disabled={!online || busy}
                    style={{ flex: 1 }}
                    onPress={() => set(true)}
                  />
                )}
                <Button
                  title="Open chat"
                  primary
                  icon={MessageSquare}
                  style={{ flex: 1.5 }}
                  onPress={open}
                />
              </View>
            </>
          )}
        </View>
      }
    >
      <Problem error={read.error || approvals.error} retry={refresh} />
      <Label strong size={21}>
        {task.description || task.instruction || "Task"}
      </Label>
      <Capsule title={task.status_line || status}>
        <Card>
          {task.status_line && <Label strong>{status}</Label>}
          {!!task.held_line && <Label>{task.held_line}</Label>}
          {!!task.checkpoint && <Label selectable>{task.checkpoint}</Label>}
          {!!task.result && (
            <>
              {task.status === "stopped" && (
                <Label size={14} tone="muted">
                  Last update before stopping
                </Label>
              )}
              <Label selectable>{task.result}</Label>
            </>
          )}
          <Label size={14} tone="muted">
            Updated {new Date(task.updated_at * 1000).toLocaleString()}
          </Label>
        </Card>
        <Checklist task={task} />
      </Capsule>
      {handovers.map((t) => (
        <Card key={t.id}>
          <Label strong>Atlas needs you on the computer</Label>
          <Label>{t.human_control?.reason}</Label>
          <Button
            title="Open screen"
            icon={Monitor}
            disabled={!online}
            primary
            onPress={() =>
              router.push({ pathname: "/screen", params: { task: t.id } })
            }
          />
        </Card>
      ))}
      {[task, ...helpers]
        .filter(
          (t) =>
            !t.stop_requested &&
            (t.wait_reason === "answer" || t.optional_question_id),
        )
        .map((t) => (
          <Question key={t.id} task={t} />
        ))}
      <NeedsList
        cards={(approvals.data?.waiting ?? []).filter(
          (c) => c.session_id === task.session_id,
        )}
      />
      <Steps task={task} />
      {!!helpers.length && (
        <Section title="Helpers">
          {helpers.map((t) => (
            <Row
              key={t.id}
              title={t.description || t.instruction}
              detail={taskStatus(t)}
              icon={Users}
              onPress={() => openTask(t.id)}
            />
          ))}
        </Section>
      )}
      {!!task.campaigns?.length && (
        <Section title="Campaigns">
          {task.campaigns.map((c) => (
            <Row
              key={c.id}
              title={c.plan.name}
              detail={c.status}
              icon={Megaphone}
              onPress={() =>
                router.push({ pathname: "/campaign", params: { id: c.id } })
              }
            />
          ))}
        </Section>
      )}
    </Page>
  );
}
