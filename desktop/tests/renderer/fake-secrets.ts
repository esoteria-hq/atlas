// The fake engine's secrets for the cloud computer's commands, as atlas/api/secret_requests.py and
// atlas/api/cloud_secret_handlers.py carry them out, the requests kept as asked cards
// (`fake-asked-cards.ts`): a run asks for one (`ask`, published as `secret_request.card`); Submit saves the value (kept in `saved`, the only place a value goes)
// and carries the chat on, Dismiss declines it, each settling it once; Settings lists the names,
// saves and deletes them.
import {
  RPC_ERROR_CODES,
  type SavedSecret,
  type SecretRequest,
  type SecretRequestState,
} from "../../src/contract/generated";
import { FakeAskedCards } from "./fake-asked-cards";
import type { FakeEngine } from "./fake-engine";

type Handlers = FakeEngine["handlers"];
type Method =
  | "secret.list"
  | "secret.save"
  | "secret.delete"
  | "secret_request.list"
  | "secret_request.submit"
  | "secret_request.dismiss";

const NOW = 1_791_550_000;

export class FakeSecrets {
  private readonly asked: FakeAskedCards<SecretRequest>;
  /** Every chat's Secret request cards, oldest first. */
  get requests(): SecretRequest[] {
    return this.asked.cards;
  }
  /** Every saved secret's value, by name: what the engine seals. */
  readonly saved = new Map<string, string>();

  constructor(private readonly engine: FakeEngine) {
    this.asked = new FakeAskedCards((request) =>
      engine.publish(request.session_id, "secret_request.card", { request }),
    );
  }

  /** A run asked for a secret (right after its request_secret step). */
  ask(request: Omit<SecretRequest, "state" | "asked_at">): SecretRequest {
    return this.asked.ask({ ...request, state: "waiting", asked_at: NOW });
  }

  private settle(request: SecretRequest, state: SecretRequestState): SecretRequest {
    request.state = state;
    request.settled_at = NOW + 60;
    return this.asked.changed(request);
  }

  private listed(): SavedSecret[] {
    return [...this.saved.keys()]
      .sort()
      .map((name) => ({ name, created_at: NOW, updated_at: NOW }));
  }

  readonly handlers: Pick<Handlers, Method> = {
    "secret.list": (_params, { answer }) => answer({ secrets: this.listed() }),
    "secret.save": ({ name, value }, { answer, refuse }) => {
      if (name === "PATH")
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "PATH is set by the cloud computer itself: choose another name.",
        });
      this.saved.set(name, value);
      answer({ name, created_at: NOW, updated_at: NOW });
    },
    "secret.delete": ({ name }, { answer, refuse }) => {
      if (!this.saved.delete(name))
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: `There's no secret named ${name}.`,
        });
      answer({ deleted: name });
    },
    "secret_request.list": ({ session_id }, { answer }) =>
      answer({ requests: this.asked.of(session_id) }),
    "secret_request.submit": ({ request_id, value }, { answer, refuse }) => {
      const request = this.waiting(request_id);
      if (!request) return refuse(NO_LONGER);
      this.saved.set(request.name, value);
      answer({ request: this.settle(request, "saved") });
      this.engine.repReplied(request.session_id, "Saved.");
    },
    "secret_request.dismiss": ({ request_id }, { answer, refuse }) => {
      const request = this.waiting(request_id);
      if (!request) return refuse(NO_LONGER);
      answer({ request: this.settle(request, "declined") });
      this.engine.repReplied(request.session_id, "Not now.");
    },
  };

  private waiting(requestId: string): SecretRequest | undefined {
    return this.asked.find(requestId, (each) => each.state === "waiting");
  }
}

const NO_LONGER = { code: RPC_ERROR_CODES.INVALID_PARAMS, message: "This card no longer waits." };
