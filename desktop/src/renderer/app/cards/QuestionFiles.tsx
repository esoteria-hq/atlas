// The files a question takes with its answer (`message_file.*`): on an Atlas card, keyed by its
// task and question, those already attached, even after a reload; in a chat, files sent like the
// composer's, which go on the rep's answer as its message's files. Each with Remove, and a picker
// for up to ten.
import type { UseQueryResult } from "@tanstack/react-query";
import { useState } from "react";
import type { TaskQuestionsResult, TaskView } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { messageFile, sendFiles, type MessageFile } from "../../store/chat-files";

export type QuestionFilesState = ReturnType<typeof useQuestionFiles>;

/** `inChat`: the question is a chat's own, whose answer is the rep's next message there, so the
 * files go as that message's and nothing ties them to the question first. */
export function useQuestionFiles(
  task: TaskView,
  asked: UseQueryResult<TaskQuestionsResult>,
  inChat = false,
) {
  const engine = useEngine();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [uploaded, setUploaded] = useState<MessageFile[]>([]);
  // Taken back here, so a read that raced the removal can't show them again.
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
      // A chat's file goes nowhere until the answer is sent: taking it off is enough.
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

/** The files attached to the answer, each with Remove; nothing when none is. */
export function QuestionFiles({ files }: { files: QuestionFilesState }) {
  if (files.files.length === 0) return null;
  return (
    <div className="flex flex-col gap-1.5">
      {files.files.map((file) => (
        <span
          key={file.id ?? file.name}
          className="flex items-center gap-2 rounded-inset bg-paper px-2.5 py-1.5 text-meta text-ink"
        >
          <Icon name="file" size="s" className="flex-none text-ink-3" />
          <span className="min-w-0 flex-1 truncate">{file.name}</span>
          <Button
            size="sm"
            variant="ghost"
            aria-label={`Remove ${file.name}`}
            disabled={files.busy || !file.id}
            onClick={() => void files.remove(file)}
          >
            Remove
          </Button>
        </span>
      ))}
    </div>
  );
}

/** The paperclip that picks files for the answer, at the start of its answer box. */
export function AttachKey({ files }: { files: QuestionFilesState }) {
  return (
    <label
      title="Attach files"
      className="flex size-7 flex-none cursor-pointer items-center justify-center rounded-[10px] text-ink-2 transition-colors hover:bg-paper-2 hover:text-ink has-[input:focus-visible]:ring-2 has-[input:focus-visible]:ring-ink"
    >
      <Icon name="clip" size="s" />
      <input
        type="file"
        multiple
        className="sr-only"
        aria-label="Files for this question"
        disabled={files.busy || !files.ready}
        onChange={(event) => {
          const picked = Array.from(event.currentTarget.files ?? []);
          event.currentTarget.value = "";
          void files.add(picked);
        }}
      />
    </label>
  );
}
