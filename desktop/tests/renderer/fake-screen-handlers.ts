// The fake engine's Screen methods: taking over and handing back the cloud computer, and its live
// view.
import type { RpcMethod } from "../../src/contract/generated";
import type { Handler } from "./fake-approval-cards-engine";
import { asksToTakeOver } from "../../src/renderer/store/screen";
import { told } from "./fake-cloud-engine";
import type { FakeEngine } from "./fake-engine";
import { type NetworkResilienceMethod, networkResilienceHandlers } from "./fake-network-resilience";

export interface ScreenControl {
  asked: "show" | "take_over" | "hand_back";
  session: string | null;
  continued?: boolean;
  window?: true;
}

type ScreenMethod = Extract<
  RpcMethod,
  | "screen.take_over"
  | "screen.show"
  | "screen.hand_back"
  | "screen.open"
  | "computer.presence"
  | "screen.state"
  | "screen.webauthn_select"
>;

export function screenHandlers(engine: FakeEngine): {
  [M in ScreenMethod | NetworkResilienceMethod]: Handler<M>;
} {
  return {
    ...networkResilienceHandlers,
    "screen.take_over": (params, { answer }) => {
      engine.screenControl.push({ asked: "take_over", session: params.session_id ?? null });
      if (params.session_id) engine.screenHeld.set(params.session_id, params.task_id ?? null);
      if (params.session_id)
        engine.publish(params.session_id, "computer.update", {
          state: "rep_has_control",
          text: "You have the cloud computer",
          page_title: null,
          page_url: null,
          held_by: "user",
          route: "cloud",
          lifecycle: "ready",
        });
      answer({ holder: "rep", message_id: null, continuation: "not_requested" });
    },
    "screen.show": (params, { answer }) => {
      engine.screenControl.push({ asked: "show", session: params.session_id ?? null });
      const held = !!params.session_id && engine.screenHeld.has(params.session_id);
      if (params.session_id && !held) engine.windowsOpen.add(params.session_id);
      answer({ holder: held ? "rep" : "atlas", message_id: null, continuation: "not_requested" });
    },
    "screen.hand_back": ({ session_id, task_id, continue_session, ending, ask }, { answer }) => {
      engine.screenControl.push({
        asked: "hand_back",
        session: session_id ?? null,
        continued: !!continue_session,
      });
      if (session_id) engine.screenHeld.delete(session_id);
      if (session_id) engine.handOvers.delete(session_id);
      if (ask && session_id) engine.cloud.keepEnding(session_id, ask, ending ?? "done");
      if (!continue_session || !session_id)
        return answer({ holder: "atlas", message_id: null, continuation: "not_requested" });
      const task = task_id
        ? engine.tasks.get(task_id)
        : [...engine.tasks.values()].find(
            (each) =>
              each.session_id === session_id &&
              each.status === "waiting" &&
              each.wait_reason === "sign-in",
          );
      const waiting = task
        ? task.status === "waiting" && task.wait_reason === "sign-in"
        : engine.stored
            .session(session_id)
            .messages.at(-1)
            ?.parts?.some(
              (part) => part.kind === "tool" && asksToTakeOver(part.name) && part.ok === true,
            );
      if (!waiting)
        return answer({
          holder: "atlas",
          message_id: null,
          task_id: task?.id ?? null,
          continuation: "not_waiting",
        });
      if (task) engine.tasks.set(task.id, { ...task, status: "ready", wait_reason: null });
      const run = engine.continueElsewhere(session_id);
      engine.startRun(run);
      answer({
        holder: "atlas",
        message_id: null,
        task_id: task?.id ?? null,
        continuation: "queued",
      });
    },
    "screen.state": ({ session_id }, { answer }) =>
      answer({
        computer: told(engine.cloud.computerTold.get(session_id)),
        holder: engine.screenHeld.has(session_id) ? "rep" : "atlas",
        task_id: engine.screenHeld.get(session_id) ?? null,
        card_waiting: [...engine.cards.values()].some(
          (card) =>
            card.session_id === session_id &&
            card.kind === "browser.send" &&
            card.status === "pending",
        ),
        ask: engine.handOvers.get(session_id) ?? null,
        ...(engine.cloud.browser ? { browser: engine.cloud.browser } : {}),
        ...(engine.windowsOpen.has(session_id) ? { shown: true } : {}),
      }),
    "screen.open": (_params, { answer, refuse }) => {
      if (engine.screenRefusal) return refuse({ code: 4503, message: engine.screenRefusal });
      const ticket = `ticket-${engine.screenTickets.length + 1}`;
      engine.screenTickets.push(ticket);
      answer({ ticket });
    },
    "computer.presence": (_params, { answer }) => answer({ action: "none", reason: "awake" }),
    "screen.webauthn_select": ({ credential_id, status }, { answer }) =>
      answer({
        status,
        credential_id: credential_id ?? null,
        message: status === "selected" ? "Selected security key." : "Security key check ended.",
      }),
  };
}
