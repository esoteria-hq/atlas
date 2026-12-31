// The files a question takes with its answer (`message_file.*`), each with Remove, and a picker for
// up to ten.
import type { UseQueryResult } from "@tanstack/react-query";
import { type DragEvent, useId, useState } from "react";
import type { TaskQuestionsResult, TaskView } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { Icon } from "../../components/icon";
import { Plate } from "../../components/plate";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { messageFile, sendFiles, type MessageFile } from "../../store/chat-files";

export type QuestionFilesState = ReturnType<typeof useQuestionFiles>;

/**
 * With `inChat`, the files go as the user's next message's and nothing ties them to the question
 * first.
 */
export function useQuestionFiles(
  task: TaskView,
  asked: UseQueryResult<TaskQuestionsResult>,
  inChat = false,
) {
  const engine = useEngine();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [uploaded, setUploaded] = useState<MessageFile[]>([]);
  const [removed, setRemoved] = useState<ReadonlySet<string>>(new Set());
  const questionId = asked.data?.question_id ?? null;
  const ownsFiles = !!asked.data?.accepts_files;
  const files = Array.from(
    new Map(
      [...(asked.data?.files ?? []).map(messageFile), ...uploaded]
        .filter((file) => !file.id || !removed.has(file.id))
        .map((file) => [file.id, file]),
    ).values(),
  );
  const run = async (work: () => Promise<void>, failed: string) => {
    setBusy(true);
    setProblem(null);
    const done = await attempt(work());
    if (!done.ok) {
      setProblem(done.error instanceof Error ? done.error.message : failed);
      void asked.refetch();
    }
    setBusy(false);
  };
  const add = (picked: File[]) =>
    run(async () => {
      if (!picked.length || !questionId) return;
      if (files.length + picked.length > 10) throw new Error("Attach at most 10 files.");
      const owner =
        ownsFiles || !inChat ? { task_id: task.id, question_id: questionId } : undefined;
      const sent = await sendFiles(engine, task.session_id, picked, owner);
      setUploaded([...uploaded, ...sent]);
    }, "The file could not be uploaded.");
  const remove = (file: MessageFile) =>
    run(async () => {
      if (!file.id || !questionId) return;
      if (ownsFiles || !inChat)
        await engine.once("message_file.remove", {
          task_id: task.id,
          question_id: questionId,
          file_id: file.id,
        });
      setRemoved(new Set([...removed, file.id]));
      setUploaded(uploaded.filter((kept) => kept.id !== file.id));
    }, "The file could not be removed.");
  return {
    files,
    sent: files.filter((file) => file.id),
    ids: files.flatMap((file) => (file.id ? [file.id] : [])),
    busy,
    problem,
    ready: !!questionId,
    add,
    remove,
  };
}

/** The files side by side, and where the question is only for files, a place to drop them. */
export function QuestionFiles({
  files,
  disabled = false,
  drops = false,
}: {
  files: QuestionFilesState;
  disabled?: boolean | undefined;
  drops?: boolean | undefined;
}) {
  const picker = useId();
  const [over, setOver] = useState(false);
  if (files.files.length === 0 && !drops) return null;
  const held = disabled || files.busy || !files.ready;
  const drag = (event: DragEvent) => {
    if (held) return;
    event.preventDefault();
    event.stopPropagation();
    setOver(event.type !== "dragleave" && event.type !== "drop");
    if (event.type === "drop") void files.add(Array.from(event.dataTransfer.files));
  };
  return (
    <div className="answers-files">
      {files.files.map((file) => (
        <span key={file.id ?? file.name} className="answers-file">
          <Plate icon="file" />
          <span className="min-w-0 flex-1 truncate text-meta font-medium text-ink">
            {file.name}
          </span>
          <Button
            size="icon-xs"
            variant="ghost"
            aria-label={`Remove ${file.name}`}
            title="Remove"
            disabled={disabled || files.busy || !file.id}
            onClick={() => void files.remove(file)}
          >
            <Icon name="x" size="xs" />
          </Button>
        </span>
      ))}
      {drops && (
        <label
          htmlFor={picker}
          data-over={over ? "" : undefined}
          className="answers-drop"
          onDragEnter={drag}
          onDragOver={drag}
          onDragLeave={drag}
          onDrop={drag}
        >
          <Icon name="clip" size="s" />
          {files.files.length > 0 ? "Add another" : "Drop a file here, or choose one"}
          <FilePicker id={picker} files={files} disabled={disabled} />
        </label>
      )}
    </div>
  );
}

function FilePicker({
  id,
  files,
  disabled,
}: {
  id: string;
  files: QuestionFilesState;
  disabled: boolean;
}) {
  return (
    <input
      id={id}
      type="file"
      multiple
      className="sr-only"
      aria-label="Files for this question"
      disabled={disabled || files.busy || !files.ready}
      onChange={(event) => {
        const picked = Array.from(event.currentTarget.files ?? []);
        event.currentTarget.value = "";
        void files.add(picked);
      }}
    />
  );
}

export function AttachKey({
  files,
  disabled = false,
}: {
  files: QuestionFilesState;
  disabled?: boolean | undefined;
}) {
  const picker = useId();
  return (
    <label
      htmlFor={picker}
      title="Attach files"
      className="flex size-7 flex-none cursor-pointer items-center justify-center rounded-[10px] text-ink-2 transition-colors hover:bg-paper-2 hover:text-ink has-[input:focus-visible]:ring-2 has-[input:focus-visible]:ring-ink"
    >
      <Icon name="clip" size="s" />
      <FilePicker id={picker} files={files} disabled={disabled} />
    </label>
  );
}
