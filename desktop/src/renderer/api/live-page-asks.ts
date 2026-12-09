// Asking the engine about the page the user is on, and what Atlas suggests asking there.
import { answerOf } from "../../shared/engine-client";
import {
  type AskedPage,
  LONGEST_PAGE_TITLE,
  LONGEST_SUGGESTION_ASK,
  LONGEST_SUGGESTION_LABEL,
  MOST_PAGE_LINES,
} from "../../contract/generated";
import type { EngineClient } from "./index";
import type { AtlasSources } from "./sources";
import { sleep } from "../lib/timers";

type Kept = { meeting: string } | { page: AskedPage };

const LINE_CHARS = 500;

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
            title: title.slice(0, LONGEST_PAGE_TITLE),
            lines: lines.slice(0, MOST_PAGE_LINES).map((line) => line.slice(0, LINE_CHARS)),
            ...(subject && { subject }),
          },
        })
      ).asks,
    reportSuggestions: {
      shown: (place, labels) =>
        engine.once("suggestion.shown", {
          place,
          labels: labels.map((label) => label.slice(0, LONGEST_SUGGESTION_LABEL)),
        }),
      picked: (place, { label, ask }, how) =>
        engine.once("suggestion.picked", {
          place,
          label: label.slice(0, LONGEST_SUGGESTION_LABEL),
          ask: ask.slice(0, LONGEST_SUGGESTION_ASK),
          how,
        }),
    },
    keptConversation: async (key) => {
      const kept = keptBy(key);
      const history =
        "meeting" in kept
          ? await engine.request("meeting.history", { meeting_id: kept.meeting })
          : await engine.request("page.history", { page: kept.page });
      const session = history.session_id ?? null;
      return session ? history.asks.map((ask) => ({ ...ask, session })) : history.asks;
    },
  };
}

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
