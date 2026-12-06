// The fake engine's stuck-card fixes and Connect cards, as atlas/store/stuck_fixes.py and
// atlas/api/connect_cards.py carry them out: Try again (`task.continue` on the card), Hand back
// with `continue_session` on a Take over card's session and Stop (`task.stop`) each take the stuck
// card off as the work carries on; Connect does
// once an account of the card's connector is connected after it got stuck, which the recovery
// loop finds (`recover`, also run on each `execution.list`). A chat's Connect card (`askToConnect`)
// settles by Not now or by connecting (naming the account that answered it; for one naming the
// account the work needs, only one that reaches it, a sign-in that misses it said once), each the
// user's next message in that chat, and every change is published as `connect.card`. One asking for
// its app's key (`key_help`) connects by its Save (`connect_card.save_key`): the key goes through
// the Connectors page's `connection.add_key`, and once it connects the recovery loop settles it.
import {
  RPC_ERROR_CODES,
  type ConnectCard,
  type ConnectionView,
  type ExecutionCard,
  type KeyProvider,
} from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

type Handlers = FakeEngine["handlers"];
type Fixed = "task.continue" | "task.stop" | "screen.hand_back" | "execution.list";

/** A connection's workspace or CRM account, by name. */
const placeOf = (connection: ConnectionView) =>
  (connection.workspace ?? connection.crm_account)?.name ?? "";

/** A name with case, spaces and marks gone, as the engine compares them. */
const keyOf = (text: string) => text.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");

/** The names its workspace goes by, as `connect_cards._places` lists them. */
function placesOf(connection: ConnectionView): string[] {
  const place = connection.workspace ?? connection.crm_account;
  // A CRM account's address isn't on the wire; a workspace's is.
  const address = connection.workspace?.address ?? "";
  const domain = connection.address.includes("@")
    ? (connection.address.split("@").at(-1) ?? "")
    : "";
  const hosts = [address, domain].filter((each) => each.includes("."));
  return [place?.name ?? "", address, domain, ...hosts.map((each) => each.split(".")[0] ?? "")];
}

/** Whether the connection is one the card's work can use, as `connect_cards.reaches` decides:
 * names in full, never a part of one. */
function reaches(card: ConnectCard, connection: ConnectionView): boolean {
  const account = card.target_account ?? "";
  const workspace = card.target_workspace ?? "";
  if (
    account &&
    ![connection.address, connection.name].some((each) => keyOf(each) === keyOf(account))
  )
    return false;
  return (
    !workspace || placesOf(connection).some((each) => each && keyOf(each) === keyOf(workspace))
  );
}

export class FakeStuckFixes {
  /** The chats' Connect cards, oldest first. */
  connectCards: ConnectCard[] = [];
  /** The connections connected when each stuck Connect card was first seen. */
  private readonly connectedBefore = new Map<string, Set<string>>();
  /** A chat's Connect cards: the connections there when each was asked, and the one that missed
   * its target that the chat was told of. */
  private readonly askedBefore = new Map<string, Set<string>>();
  private readonly missedBy = new Map<string, string>();

  constructor(private readonly engine: FakeEngine) {}

  /** Atlas asked to connect `connector` in a chat: its card, published after the step. */
  askToConnect(card: Omit<ConnectCard, "state" | "asked_at">): ConnectCard {
    const asked: ConnectCard = { ...card, state: "waiting", asked_at: Date.now() / 1000 };
    this.askedBefore.set(asked.id, new Set(this.engine.connections.map((each) => each.id)));
    this.connectCards.push(asked);
    this.engine.publish(asked.session_id, "connect.card", { card: structuredClone(asked) });
    return asked;
  }

  /** The recovery loop: a stuck Connect card whose connector was connected since carries its
   * work on, and a chat's waiting Connect card for it settles as connected. */
  recover(): void {
    for (const work of this.engine.executions.values()) {
      if (work.stuck_fix !== "connect" || !work.stuck_connector) continue;
      const before = this.connectedBefore.get(work.id) ?? this.connectedNow(work.stuck_connector);
      this.connectedBefore.set(work.id, before);
      const since = [...this.connectedNow(work.stuck_connector)].some((id) => !before.has(id));
      if (since) this.carriedOn(work);
    }
    for (const card of this.connectCards) {
      if (card.state !== "waiting") continue;
      // Made since it was asked, as atlas/store/connect_cards.py counts them.
      const before = this.askedBefore.get(card.id) ?? new Set<string>();
      const made = this.engine.connections.filter(
        (each) =>
          each.provider === card.connector && each.state === "connected" && !before.has(each.id),
      );
      const answered = made.filter((each) => reaches(card, each)).at(-1);
      const newest = made.at(-1);
      if (answered) {
        // The account that answered it, as atlas/store/connect_cards.py `connected_as` names it.
        card.connected_account = answered.address;
        card.connected_workspace = placeOf(answered);
        card.missed_account = card.missed_workspace = "";
        const as = card.target_account || card.target_workspace ? ` as ${answered.address}` : "";
        this.settle(card, "connected", `I connected ${card.name}${as}: carry on.`);
      } else if (newest && (card.target_account || card.target_workspace)) {
        if (this.missedBy.get(card.id) === newest.id) continue;
        // A sign-in that misses the card's target: said once, and the work waits on.
        this.missedBy.set(card.id, newest.id);
        card.missed_account = newest.address;
        card.missed_workspace = placeOf(newest);
        this.engine.publish(card.session_id, "connect.card", { card: structuredClone(card) });
      }
    }
  }

  private connectedNow(connector: string): Set<string> {
    const ids = this.engine.connections
      .filter((each) => each.provider === connector && each.state === "connected")
      .map((each) => each.id);
    return new Set(ids);
  }

  private settle(card: ConnectCard, state: ConnectCard["state"], said: string): void {
    card.state = state;
    this.engine.publish(card.session_id, "connect.card", { card: structuredClone(card) });
    this.engine.repReplied(card.session_id, said);
  }

  /** The stuck card is off: its work runs again. */
  private carriedOn(work: ExecutionCard): void {
    Object.assign(work, { stuck_reason: null, stuck_fix: null, stuck_connector: null });
    work.needs_you = false;
    work.task.status = "running";
    work.task.wait_reason = null;
  }

  private stuckWith(fix: ExecutionCard["stuck_fix"], matches: (work: ExecutionCard) => boolean) {
    return [...this.engine.executions.values()].find(
      (work) => work.stuck_reason && work.stuck_fix === fix && matches(work),
    );
  }

  /** A chat's Connect cards, read and settled by Not now or a key's Save. */
  readonly handlers: Pick<
    Handlers,
    "connect_card.list" | "connect_card.not_now" | "connect_card.save_key"
  > = {
    "connect_card.list": ({ session_id }, { answer }) =>
      answer({
        cards: structuredClone(this.connectCards.filter((card) => card.session_id === session_id)),
      }),
    "connect_card.not_now": ({ card_id }, { answer, refuse }) => {
      const card = this.connectCards.find((each) => each.id === card_id);
      if (!card || card.state !== "waiting")
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "This Connect card no longer waits.",
        });
      this.settle(card, "not_now", `Not now: do what you can without ${card.name}.`);
      answer({ card: structuredClone(card) });
    },
    "connect_card.save_key": ({ card_id, key }, { socket, answer, refuse }) => {
      const card = this.connectCards.find((each) => each.id === card_id);
      if (!card || card.state !== "waiting")
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "This Connect card no longer waits.",
        });
      if (!card.key_help)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: `${card.name} connects on the Connectors page.`,
        });
      this.engine.handlers["connection.add_key"](
        { connector: card.connector as KeyProvider, key, settings: {} },
        {
          socket,
          refuse,
          answer: ({ refused }) => {
            if (!refused) this.recover();
            answer({ card: structuredClone(card), refused });
          },
        },
      );
    },
  };

  /** The fixes, each before (or instead of) the engine's own handler for its method. */
  around(base: Handlers): Pick<Handlers, Fixed> {
    return {
      "task.continue": (params, exchange) => {
        const work = this.stuckWith("try_again", (each) => each.id === params.task_id);
        if (work) this.carriedOn(work);
        base["task.continue"](params, exchange);
      },
      "task.stop": (params, exchange) => {
        const work = this.engine.executions.get(params.task_id);
        if (work) Object.assign(work, { stuck_reason: null, stuck_fix: null, needs_you: false });
        base["task.stop"](params, exchange);
      },
      "screen.hand_back": (params, exchange) => {
        const work = this.stuckWith(
          "take_over",
          (each) => each.task.session_id === params.session_id,
        );
        if (!work || !params.continue_session) return base["screen.hand_back"](params, exchange);
        this.engine.screenControl.push({
          asked: "hand_back",
          session: params.session_id ?? null,
          continued: true,
        });
        this.carriedOn(work);
        exchange.answer({ holder: "atlas", message_id: null, continuation: "not_requested" });
      },
      "execution.list": (params, exchange) => {
        this.recover();
        base["execution.list"](params, exchange);
      },
    };
  }
}
