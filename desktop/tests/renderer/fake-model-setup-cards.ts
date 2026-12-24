// Model setup cards in FakeEngine: `model_setup_card.list`, `.not_now`, `.save_key`.
import {
  RPC_ERROR_CODES,
  type EventPayloads,
  type ModelSetupCard,
  type RpcMethods,
} from "../../src/contract/generated";

type Method = "model_setup_card.list" | "model_setup_card.not_now" | "model_setup_card.save_key";
type Handlers = {
  [M in Method]: (
    params: RpcMethods[M]["params"],
    exchange: {
      answer(result: RpcMethods[M]["result"]): void;
      refuse(error: { code: number; message: string }): void;
    },
  ) => void;
};

type PublishCard = (sessionId: string, payload: EventPayloads["model_setup.card"]) => void;

export class FakeModelSetupCards {
  readonly cards: ModelSetupCard[] = [];
  refuseNext: string | null = null;
  private readonly publish: PublishCard;

  constructor(publish: PublishCard) {
    this.publish = publish;
  }

  ask(card: ModelSetupCard): void {
    this.cards.push(card);
    this.publish(card.session_id, { card: structuredClone(card) });
  }

  /** The capability was set up elsewhere, as signing in to OpenRouter does: the card settles. */
  settled(cardId: string, label: string): void {
    const card = this.cards.find((each) => each.id === cardId);
    if (!card) throw new Error(`no card ${cardId}`);
    Object.assign(card, { state: "configured", configured_label: label, providers: [] });
    this.publish(card.session_id, { card: structuredClone(card) });
  }

  readonly handlers: Handlers = {
    "model_setup_card.list": ({ session_id }, { answer }) =>
      answer({
        cards: structuredClone(this.cards.filter((card) => card.session_id === session_id)),
      }),
    "model_setup_card.not_now": ({ card_id }, { answer, refuse }) => {
      const card = this.cards.find((each) => each.id === card_id);
      if (!card || card.state !== "waiting")
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "This model setup card no longer waits.",
        });
      card.state = "not_now";
      card.reusable_provider = null;
      card.providers = [];
      this.publish(card.session_id, { card: structuredClone(card) });
      answer({ card: structuredClone(card) });
    },
    "model_setup_card.save_key": ({ card_id, provider }, { answer, refuse }) => {
      const card = this.cards.find((each) => each.id === card_id);
      if (!card || card.state !== "waiting")
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "This model setup card no longer waits.",
        });
      if (this.refuseNext) {
        const refused = this.refuseNext;
        this.refuseNext = null;
        return answer({ card: structuredClone(card), refused });
      }
      const matched = card.providers?.find((each) => each.id === provider);
      card.state = "configured";
      card.configured_label = matched ? `${matched.name} · ${matched.model}` : provider;
      card.reusable_provider = null;
      card.providers = [];
      this.publish(card.session_id, { card: structuredClone(card) });
      answer({ card: structuredClone(card), refused: null });
    },
  };
}
