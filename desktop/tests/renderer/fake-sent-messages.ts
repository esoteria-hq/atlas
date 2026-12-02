// The fake engine's note of each message sent under the desktop's own id (client_message_id):
// the same id sent again answers as it first did and runs once, and prompt.status says whether
// one landed.
import type { PromptSubmitResult } from "../../src/contract/generated";
import type { Handler } from "./fake-approval-cards-engine";

export class FakeSentMessages {
  private readonly sent = new Map<string, PromptSubmitResult>();

  /** `submit`, but a message sent again under an id that landed answers as it first did. */
  once(submit: Handler<"prompt.submit">): Handler<"prompt.submit"> {
    return (params, exchange) => {
      const key = params.client_message_id && `${params.session_id} ${params.client_message_id}`;
      const first = key ? this.sent.get(key) : undefined;
      if (first) return exchange.answer(first);
      submit(params, {
        ...exchange,
        answer: (result) => {
          if (key) this.sent.set(key, result);
          exchange.answer(result);
        },
      });
    };
  }

  readonly handlers: { "prompt.status": Handler<"prompt.status"> } = {
    "prompt.status": ({ session_id, client_message_id }, { answer }) => {
      const landed = this.sent.get(`${session_id} ${client_message_id}`);
      answer({ received: landed !== undefined, message_id: landed?.message_id ?? null });
    },
  };
}
