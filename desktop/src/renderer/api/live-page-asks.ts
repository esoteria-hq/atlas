// Asking the engine about the page the rep is on, in every build: a meeting (`meeting.ask`), a
// person's record, a Rolodex page (its Fix box, where Atlas changes the page now) or a document
// (`page.ask`), each kept by the engine under the page's conversation key ("meeting-page:<id>",
// "person-page:<id>", "rolodex-page:<path>", "document-page:<id>"), with what Atlas's window
// showed when the question was said over it. The engine acknowledges the work at once; the answer
// is the task's result, given with the page's session, where a routine Atlas proposed answering
// waits. Other pages' asks stay hidden (`pageAsks`). What Atlas suggests asking on any page is
// `page.suggest`, from what the page shows; what the user was shown and picked of it is reported
// with `suggestion.shown` and `suggestion.picked`, each once per intent.
import { answerOf } from "../../shared/engine-client";
import type { AskedPage } from "../../contract/generated";
import type { EngineClient } from "./index";
import type { AtlasSources } from "./sources";
import { sleep } from "../lib/timers";

type Kept = { meeting: string } | { page: AskedPage };

/** The most of a page's lines Atlas suggests from, and of its title and each line sent (the
 * engine's `SuggestedPage`; it cuts each line again). */
const SUGGESTED_FROM = 80;
const TITLE_CHARS = 300;
const LINE_CHARS = 500;
/** The longest label a report sends (the engine's `SuggestionLabel`). */
const LABEL_CHARS = 80;

/** The page a conversation key names; a key no page keeps is refused. */
function keptBy(key: string): Kept {
  const [kind, ...rest] = key.split(":");
  const id = rest.join(":");
  if (!id) throw new Error("This conversation isn't kept on a page.");
  if (kind === "meeting-page") return { meeting: id };
  if (kind === "person-page") return { page: { kind: "person", id } };
  if (kind === "rolodex-page") return { page: { kind: "rolodex", id } };
  if (kind === "document-page") return { page: { kind: "document", id } };
  throw new Error("This conversation isn't kept on a page.");
}

export function livePageAsks(
  engine: EngineClient,
): Pick<
  AtlasSources,
  "pageAsks" | "askAboutPage" | "keptConversation" | "suggestAsks" | "reportSuggestions"
> {
  return {
    pageAsks: ["meeting", "person", "rolodex", "document"],
    askAboutPage: async (page, question, _before, onScreen) => {
      const kept = keptBy(page.conversation ?? "");
      const said = onScreen && { on_screen: onScreen };
      const answer =
        "meeting" in kept
          ? await engine
              .once("meeting.ask", {
                meeting_id: kept.meeting,
                text: question,
                ...said,
              })
              .then(answerOf)
          : await engine
              .once("page.ask", { page: kept.page, text: question, ...said })
              .then(answerOf);
      const text =
        answer.status === "streaming"
          ? await taskResult(engine, answer.session_id, answer.task_id)
          : answer.text;
      return {
        text,
        looked: "meeting" in kept ? ["meetings"] : [],
        session: answer.session_id ?? null,
      };
    },
    suggestAsks: async ({ kind, title, lines, subject }) =>
      (
        await engine.request("page.suggest", {
          page: {
            kind,
            title: title.slice(0, TITLE_CHARS),
            lines: lines.slice(0, SUGGESTED_FROM).map((line) => line.slice(0, LINE_CHARS)),
            ...(subject && { subject }),
          },
        })
      ).asks,
    reportSuggestions: {
      shown: (place, labels) =>
        engine.once("suggestion.shown", {
          place,
          labels: labels.map((label) => label.slice(0, LABEL_CHARS)),
        }),
      picked: (place, { label, ask }, how) =>
        engine.once("suggestion.picked", {
          place,
          label: label.slice(0, LABEL_CHARS),
          ask: ask.slice(0, LINE_CHARS),
          how,
        }),
    },
    keptConversation: async (key) => {
      const kept = keptBy(key);
      return "meeting" in kept
        ? (await engine.request("meeting.history", { meeting_id: kept.meeting })).asks
        : (await engine.request("page.history", { page: kept.page })).asks;
    },
  };
}

/** The accepted task's result once it stops running, or why it stopped. */
async function taskResult(
  engine: EngineClient,
  sessionId?: string | null,
  taskId?: string | null,
): Promise<string> {
  if (!sessionId || !taskId) throw new Error("Atlas did not return this page's task.");
  while (true) {
    const { tasks } = await engine.request("task.list", { session_id: sessionId });
    const task = tasks.find((one) => one.id === taskId);
    if (!task) throw new Error("This page's task is no longer available.");
    if (task.status !== "ready" && task.status !== "running")
      return task.result || `Task ${task.status}: ${task.wait_reason ?? task.status}.`;
    await sleep(1000);
  }
}
