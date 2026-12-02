// Source setup fixtures answer the same bounded public configuration contracts as the engine.
import type { FakeEngine } from "./fake-engine";
import type { WebhookBindingView, WebhookField } from "../../src/contract/generated";
import { RPC_ERROR_CODES } from "../../src/contract/generated";

type SavedWebhook = WebhookBindingView & { routineId: string };

export class FakeSourceSetups {
  constructor(private readonly engine: Pick<FakeEngine, "routines">) {}
  readonly webhooks = new Map<string, SavedWebhook>();
  readonly handlers: Pick<
    FakeEngine["handlers"],
    "webhook.list" | "webhook.create" | "webhook.rotate" | "webhook.history"
  > = {
    "webhook.list": ({ routine_id }, { answer }) =>
      answer({
        webhooks: [...this.webhooks.values()].filter((value) => value.routineId === routine_id),
      }),
    "webhook.create": ({ routine_id, fields }, { answer }) => {
      const route = (this.webhooks.size + 1).toString(16).padStart(32, "0");
      this.webhooks.set(route, {
        routineId: routine_id,
        route,
        path: `/events/custom/${route}`,
        fields: fields as WebhookField[],
        verified: false,
        generation: 1,
      });
      answer({
        route,
        path: `/events/custom/${route}`,
        secret: "test-only-signing-secret-generation-1",
      });
    },
    "webhook.rotate": ({ route }, { answer, refuse }) => {
      const binding = this.webhooks.get(route);
      if (!binding)
        return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: "Webhook removed" });
      const routine = this.engine.routines.get(binding.routineId);
      if (routine) routine.enabled = false;
      binding.generation++;
      binding.verified = false;
      answer({
        route,
        path: binding.path,
        secret: `test-only-signing-secret-generation-${binding.generation}`,
      });
    },
    "webhook.history": ({ route }, { answer, refuse }) => {
      const binding = this.webhooks.get(route);
      if (!binding)
        return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: "Webhook removed" });
      answer({
        verified: binding.verified,
        generation: binding.generation,
        deliveries: binding.verified
          ? [
              {
                delivery_id: "verified-test",
                received_at: 1800000000,
                generation: binding.generation,
              },
            ]
          : [],
      });
    },
  };
}
