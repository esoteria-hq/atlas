// Make's tests' world: published files the engine keeps, Make opened from the rail, and a make's
// chat's task.
import { screen } from "@testing-library/react";
import type { ArtifactView, TaskView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { type MainWindowOptions, openMainWindow, railTo } from "./open-main-window";

let n = 0;

/** A file Atlas published, kept by the engine with its bytes. */
export function publish(
  engine: FakeEngine,
  over: Partial<ArtifactView> & Pick<ArtifactView, "name">,
): ArtifactView {
  n += 1;
  const file: ArtifactView = {
    id: `pub-${n}`,
    task_id: "task",
    session_id: "chat-elsewhere",
    reply_id: 1,
    kind: "image",
    media_type: "image/png",
    size: 1000 * n,
    digest: `digest-${n}`,
    created_at: Date.now() / 1000 - 60 * n,
    ...over,
  };
  engine.publishedFiles.set(file.id, file);
  engine.publishedBytes.set(file.id, new Uint8Array([137, 80, 78, 71]));
  return file;
}

/** The make's chat's task, as the engine lists it. */
export function makeTask(
  engine: FakeEngine,
  session: string,
  status: TaskView["status"],
  wait: string | null = null,
): void {
  engine.tasks.set(`task-${session}`, {
    id: `task-${session}`,
    session_id: session,
    instruction: "make",
    parent_id: null,
    status,
    wait_reason: wait,
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    reserved_usd: 0,
    created_at: 1,
    updated_at: 2,
  });
}

export async function openMake(engine = new FakeEngine(), options: MainWindowOptions = {}) {
  const window = await openMainWindow({ ...options, engine });
  await railTo(window.user, "Make");
  await screen.findByRole("heading", { level: 1, name: "Make" });
  return window;
}

export const makeBox = () => screen.getByRole("textbox", { name: "Say what to make" });
export const tiles = () => [...document.querySelectorAll<HTMLElement>("[data-piece]")];

/** The user's words the engine took in a chat, in order. */
export const sentIn = (engine: FakeEngine, session: string): string[] =>
  (engine.stored.get(session)?.messages ?? [])
    .filter((message) => message.role === "rep")
    .map((message) => message.text);
