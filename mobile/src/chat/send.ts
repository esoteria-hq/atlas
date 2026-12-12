import { fromByteArray } from "base64-js";
import {
  MESSAGE_FILES,
  type MessageFileView,
  type SessionCreateParams,
} from "../../../desktop/src/contract/generated";
import { answerOf, type EngineClient } from "../engine";

export function answerText(questions: string[], answers: string[]) {
  if (questions.length === 1 && answers[0] !== "skipped") return answers[0];
  return questions
    .map((question, index) => question + ": " + answers[index])
    .join("\n");
}

export type Owner = { task_id: string; question_id: string };

export async function upload(
  engine: EngineClient,
  session_id: string,
  file: { name: string; media_type: string; bytes: Uint8Array; sha256: string },
  progress: (n: number) => void,
  owner?: Owner,
): Promise<MessageFileView> {
  const { name, media_type, bytes, sha256 } = file;
  const { file_id } = answerOf(
    await engine.once("message_file.start", {
      session_id,
      name,
      media_type,
      size: bytes.length,
      ...owner,
    }),
  );
  let offset = 0;
  while (offset < bytes.length) {
    const data = fromByteArray(
      bytes.subarray(offset, offset + MESSAGE_FILES.chunkBytes),
    );
    const { received } = answerOf(
      await engine.once("message_file.write", { file_id, offset, data }),
    );
    if (received <= offset || received > bytes.length)
      throw new Error("Atlas couldn’t confirm the upload.");
    offset = received;
    progress(Math.floor((offset * 100) / bytes.length));
  }
  return answerOf(await engine.once("message_file.finish", { file_id, sha256 }))
    .file;
}

export async function submit(
  engine: EngineClient,
  sessionId: string | undefined,
  text: string,
  fileNames: string[],
  files: (id: string) => Promise<string[]>,
  replaceId?: number,
  origin?: Pick<SessionCreateParams, "area" | "starter">,
) {
  return answerOf(
    await engine.command(
      "send a message",
      { sessionId, text, fileNames, replaceId, origin },
      async (key) => {
        const id =
          sessionId ??
          (await engine.once("session.create", origin ?? {}, { under: key }))
            .session_id;
        const file_ids = await files(id);
        await engine.request(
          "prompt.submit",
          {
            session_id: id,
            client_message_id: key.value,
            text,
            file_ids,
            ...(replaceId !== undefined
              ? {
                  truncate_before_message_id: replaceId,
                  confirm_truncate: true,
                }
              : {}),
          },
          { waitForRun: true },
        );
        return id;
      },
    ),
  );
}
