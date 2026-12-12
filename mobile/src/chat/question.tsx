import { useState } from "react";
import { View } from "react-native";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Paperclip } from "lucide-react-native";
import type {
  TaskView,
  TaskQuestionsResult,
} from "../../../desktop/src/contract/generated";
import { useAtlas } from "../runtime";
import { answerOf } from "../engine";
import { Button, Card, Field, Label, Problem, Capsule } from "../ui";
import { useFiles } from "./composer";
import { answerText } from "./send";

export function Question({ task }: { task: TaskView }) {
  const { engine, online } = useAtlas();
  const result = useQuery({
    queryKey: ["chats", task.session_id, "question", task.id],
    enabled: online,
    queryFn: () => engine.request("task.questions", { task_id: task.id }),
  });
  const q = result.data;
  if (
    !q?.question_id ||
    !q.questions.length ||
    (q.set_aside_until ?? 0) > Date.now() / 1000
  )
    return <Problem error={result.error} retry={() => void result.refetch()} />;
  return (
    <QuestionForm
      task={task}
      key={q.question_id}
      data={q}
      question_id={q.question_id}
    />
  );
}

function QuestionForm({
  task,
  data,
  question_id,
}: {
  task: TaskView;
  data: TaskQuestionsResult;
  question_id: string;
}) {
  const { engine, online } = useAtlas();
  const queries = useQueryClient();
  const files = useFiles();
  const [values, set] = useState(() => data.questions.map(() => ""));
  const answer = useMutation({
    mutationFn: async (answers: string[]) => {
      const owner = { task_id: task.id, question_id };
      const file_ids = answers.every((a) => a === "skipped")
        ? []
        : [
            ...(data.files ?? []).map((f) => f.id),
            ...(await files.send(task.session_id, owner)),
          ];
      const text = answerText(
        data.questions.map((q) => q.question),
        answers,
      );
      const result = answerOf(
        await engine.once("task.answer", { ...owner, text, answers, file_ids }),
      );
      if (!result.accepted)
        throw new Error("This question changed. Refresh the chat.");
    },
    onSettled: async () => {
      await queries.invalidateQueries({ queryKey: ["chats"] });
      void queries.invalidateQueries({ queryKey: ["tasks"] });
    },
  });
  const busy = answer.isPending || !online || files.picking;
  const single = data.questions.length === 1;
  return (
    <Capsule title="Needs you">
      <Card>
        {!!data.happened && <Label>{data.happened}</Label>}
        {data.questions.map((q, i) => {
          const change = (v: string) =>
            set(values.map((old, j) => (j === i ? v : old)));
          const picks = values[i].split("\n").filter(Boolean);
          const custom = picks.filter((p) => !q.options.includes(p));
          return (
            <View key={i} style={{ gap: 9 }}>
              <Label strong>{q.question}</Label>
              {!!q.help_text && (
                <Label size={14} tone="muted">
                  {q.help_text}
                </Label>
              )}
              {q.options.map((option) => {
                const d = q.option_details?.[option];
                return (
                  <View key={option} style={{ gap: 4 }}>
                    <Button
                      disabled={busy}
                      title={option}
                      destructive={q.danger === option || d?.style === "danger"}
                      primary={picks.includes(option)}
                      onPress={() => {
                        if (q.multi_select)
                          change(
                            (picks.includes(option)
                              ? picks.filter((v) => v !== option)
                              : [...picks, option]
                            ).join("\n"),
                          );
                        else if (
                          single &&
                          !data.accepts_files &&
                          q.danger !== option &&
                          d?.style !== "danger"
                        )
                          answer.mutate([option]);
                        else change(option);
                      }}
                    />
                    {!!d?.description && (
                      <Label tone="muted" size={14}>
                        {d.description}
                      </Label>
                    )}
                  </View>
                );
              })}
              {(!q.options.length || q.allow_custom !== false) && (
                <Field
                  editable={!busy}
                  accessibilityLabel={q.question}
                  placeholder={
                    q.options.length
                      ? "Or write your own answer"
                      : "Your answer"
                  }
                  value={custom.join("\n")}
                  onChangeText={(value) =>
                    change(
                      q.multi_select
                        ? [
                            ...picks.filter((p) => q.options.includes(p)),
                            value,
                          ].join("\n")
                        : value,
                    )
                  }
                />
              )}
            </View>
          );
        })}
        {data.accepts_files && (
          <>
            {data.files?.map((f) => (
              <Label key={f.id}>{f.name}</Label>
            ))}
            {files.chips(busy)}
            <Button
              icon={Paperclip}
              title="Attach a file"
              disabled={busy}
              onPress={files.pick}
            />
          </>
        )}
        <Problem error={answer.error} />
        <View style={{ flexDirection: "row", gap: 8 }}>
          <Button
            title="Skip"
            disabled={busy}
            onPress={() => answer.mutate(values.map(() => "skipped"))}
          />
          {(values.some(Boolean) ||
            !!files.selected.length ||
            !!data.files?.length) && (
            <Button
              title="Answer"
              primary
              style={{ flex: 1 }}
              disabled={busy || (!single && values.some((v) => !v.trim()))}
              busy={answer.isPending}
              onPress={() =>
                answer.mutate(
                  values.map(
                    (v) =>
                      v.trim() ||
                      [...(data.files ?? []), ...files.selected]
                        .map((f) => f.name)
                        .join(", "),
                  ),
                )
              }
            />
          )}
        </View>
      </Card>
    </Capsule>
  );
}
