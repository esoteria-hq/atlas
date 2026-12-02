// The fake engine's approval cards (fake-engine.ts builds on it): the cards it keeps, how each
// ends (sent, failed, what an app or Instantly said), and the approval.* methods that list,
// decide and read them, as the engine answers them: a decision taken once (a spoken yes never
// sends a click-only card; the rep's edits applied, a card's files kept at the positions that
// stay), a reply's original and thread, a card file's bytes, words, sheets and drawn picture,
// and a website card's picture.
import {
  CARD_REFUSALS,
  RPC_ERROR_CODES,
  type AppActionOutcome,
  type AppLaunchOutcome,
  type ApprovalCard,
  type CardOutcome,
  type ApprovalDecideResult,
  type ApprovalEdits,
  type ApprovalStatus,
  type EventPayloads,
  type EventType,
  type FinancePurchase,
  type RpcFailure,
  type RpcMethod,
  type RpcMethods,
  type RpcRequest,
  type SpendOutcome,
} from "../../src/contract/generated";
import { FakeCardAttention } from "./fake-card-attention";
import { engineOutcome, type Kept, NOTHING_KEPT, type OutcomeCard } from "./fake-card-outcome";
import { FakeConnectionsEngine } from "./fake-connections-engine";
import { FakePasskeys } from "./fake-passkeys";
import type { FakeSocket } from "./fake-socket";

/** One request being answered: the socket it came on, and its answer or refusal. */
export interface Exchange<M extends RpcMethod> {
  socket: FakeSocket;
  answer(result: RpcMethods[M]["result"]): void;
  refuse(error: RpcFailure["error"]): void;
}

/** How the engine answers one method. */
export type Handler<M extends RpcMethod> = (
  params: RpcMethods[M]["params"],
  exchange: Exchange<M>,
) => void;

type CardMethod =
  | "approval.list"
  | "approval.decide"
  | "approval.decide_all"
  | "approval.decision_status"
  | "approval.editing"
  | "approval.original"
  | "approval.thread"
  | "approval.card_file"
  | "approval.card_file_text"
  | "approval.card_file_sheets"
  | "approval.card_file_picture"
  | "approval.picture";

/** The part of a card an outcome lands on. */
type OutcomePart = "spend" | "app_action" | "app_launch" | "finance" | "campaign";

export abstract class FakeApprovalCardsEngine extends FakeConnectionsEngine {
  /** Every approval card a run proposed, by id, as the engine keeps it. */
  readonly cards = new Map<string, ApprovalCard>();
  /** This computer's passkey as the engine knows it, and its check on a card with a charge. */
  readonly passkeys = new FakePasskeys(this.cards);
  private readonly acceptedDecisions = new Map<string, { cardId: string; request: string }>();
  /** Every request the engine received, in arrival order. */
  readonly requests: RpcRequest[] = [];
  /** A reply card's original email, by card (and `card:message` for one message of its thread),
   * as `approval.original` answers it; "QUOTED" in its page is folded away until asked. */
  readonly originals = new Map<string, RpcMethods["approval.original"]["result"]>();
  /** A reply card's thread, by card, as `approval.thread` answers it. */
  readonly threads = new Map<string, RpcMethods["approval.thread"]["result"]["messages"]>();
  /** What a card file holds, by `card:index`. */
  readonly cardFiles = new Map<string, string>();
  /** The words the engine reads of a card file, by `card:index`. */
  readonly cardWords = new Map<string, string>();
  /** A card's workbook's sheets as the engine reads them, by `card:index`. */
  readonly cardSheets = new Map<
    string,
    RpcMethods["approval.card_file_sheets"]["result"]["sheets"]
  >();
  /** A card's HEIC or TIFF as the engine draws it for the pane, by `card:index`. */
  readonly cardPictures = new Map<string, RpcMethods["approval.card_file_picture"]["result"]>();
  /** Set to refuse every approval decision with this reason. */
  decisionRefusal: string | null = null;
  /** The picture (a JPEG, base64) each browser.send card has, by card id. */
  readonly pictures = new Map<string, string>();
  /** The website card each chat's Screen is handed to the user for (Send it myself) until they
   * hand it back, by session: the hand-over a Hand back names to wake Atlas. */
  readonly handOvers = new Map<string, string>();
  /** What the engine kept of a card besides the card, by card id: an email it saved to Drafts,
   * why Atlas withdrew it (`expire`, `cancelByNewMessage`, `savedToDrafts`). */
  readonly kept = new Map<string, Kept>();
  /** False for an engine older than `ApprovalCard.outcome`, which sends cards without one. */
  sendsOutcome = true;

  /** As the engine's card views: every approval card goes on the wire with its outcome, decided
   * from the card as it stands and what was kept of it. */
  readonly onTheWire = (_key: string, value: unknown): unknown =>
    this.sendsOutcome && isCardOnTheWire(value)
      ? { ...value, outcome: engineOutcome(value, this.kept.get(value.id) ?? NOTHING_KEPT) }
      : value;

  /** Not now, Dismiss and Bring back on the rep's cards (fake-card-attention.ts). */
  abstract readonly attention: FakeCardAttention;

  /** A draft's Allow these recipients was added to Allow automatically once `card`'s send went,
   * for who it went to. */
  protected abstract keepAllowRule(card: ApprovalCard): void;

  /** Push an event for a session to the sockets attached to it (an approval card's to all). */
  abstract publish<T extends EventType>(
    sessionId: string,
    type: T,
    payload: EventPayloads[T],
  ): void;

  /** A card waits for the rep, proposed in `card.session_id` (a Compose press, a chat): the
   * engine keeps it and tells every socket. */
  waiting(card: ApprovalCard): void {
    this.cards.set(card.id, structuredClone(card));
    this.publish(card.session_id, "approval.request", { card: structuredClone(card) });
  }

  /** How long the engine holds a card open in an editor, as `approval.editing` answers. */
  editingHoldSeconds = 60;

  /** Every `approval.editing` the desktop sent, in order: a card open in an editor, or closed. */
  get editing(): RpcMethods["approval.editing"]["params"][] {
    return this.requests.flatMap((request) =>
      request.method === "approval.editing"
        ? [request.params as RpcMethods["approval.editing"]["params"]]
        : [],
    );
  }

  /** Every approval decision the desktop sent, in order. */
  get decisions(): RpcMethods["approval.decide"]["params"][] {
    return this.requests.flatMap((request) =>
      request.method === "approval.decide"
        ? [request.params as RpcMethods["approval.decide"]["params"]]
        : [],
    );
  }

  /** Why the engine refuses `params` on the waiting `card`, as it would; null when it takes it. */
  private decideRefusal(
    card: ApprovalCard,
    params: RpcMethods["approval.decide"]["params"],
  ): RpcFailure["error"] | null {
    const { decision, by, expected_revision = 1 } = params;
    if ((card.content_revision ?? 1) !== expected_revision)
      return {
        code: RPC_ERROR_CODES.INVALID_PARAMS,
        message: CARD_REFUSALS.changed,
      };
    if (card.status !== "pending" || decision === "try_again")
      return { code: RPC_ERROR_CODES.ALREADY_DECIDED, message: alreadyDecided(card) };
    // As the engine: a spoken yes never sends a click-only card.
    if (decision === "approve" && by === "spoken" && card.click_only)
      return { code: RPC_ERROR_CODES.NEEDS_A_CLICK, message: CARD_REFUSALS.needsAClick };
    // As the engine: a card that spends goes only with this computer's passkey's signature.
    const unsigned = decision === "approve" ? this.passkeys.refusal(card, params.passkey) : null;
    if (unsigned) return unsigned;
    // As the engine: Allow these recipients rides only with a pressed Send on a card offering it.
    if (!params.allow_recipients) return null;
    if (by !== "pressed")
      return { code: RPC_ERROR_CODES.NEEDS_A_CLICK, message: CARD_REFUSALS.needsAClick };
    if (decision !== "approve" || card.draft_mode !== "draft" || !card.draft_rule)
      return {
        code: RPC_ERROR_CODES.INVALID_PARAMS,
        message: CARD_REFUSALS.noRuleToAllow,
      };
    return null;
  }

  /** The user's edits on `card` as the engine applies them: a website card's fields, a CRM card's
   * new values and note, any other card's fields, and the files that stay. */
  private applyEdits(card: ApprovalCard, edits: ApprovalEdits | null | undefined): void {
    const changes = Object.fromEntries(
      Object.entries(edits ?? {}).filter(
        ([field, value]) => field !== "files" && value !== null && value !== undefined,
      ),
    );
    this.keepFiles(card, edits);
    if (card.browser && edits && "fields" in edits) {
      for (const field of card.browser.fields)
        field.value = edits.fields[field.label] ?? field.value;
      card.edited = Object.keys(edits.fields).length > 0;
    } else if (Object.keys(changes).length) {
      if (card.crm) {
        for (const each of card.crm.changes)
          each.new = (changes[each.field] as string | undefined) ?? each.new;
        card.crm.note = (changes.note as string | undefined) ?? card.crm.note;
      } else Object.assign(card.email ?? card.calendar ?? card.slack ?? card.spend ?? {}, changes);
      if (card.spend) card.spend.estimated_credits = card.spend.count * card.spend.credits_each;
      card.edited = true;
    }
  }

  /** The card ends as `status` (sent, failed, dismissed, …), as an approval.update says, with
   * why (`problem`) or where to see what was done (`link`). */
  settleCard(
    id: string,
    status: ApprovalStatus,
    problem: string | null = null,
    link: string | null = null,
    /** When the user's yes sent it on its way, in seconds; as approved when not given. */
    decidedAt?: number,
  ): void {
    const card = this.cards.get(id);
    if (!card) throw new Error(`no card ${id}`);
    // As the engine: a card that failed with nothing gone stays in front of the rep, stuck.
    Object.assign(card, { status, problem, link, stuck: status === "failed" });
    // As the engine: the rule a draft's Send carried is added once it went, dropped otherwise.
    if (card.draft_rule_outcome === "on_send" && status !== "sending") {
      if (status === "sent") this.keepAllowRule(card);
      card.draft_rule_outcome = status === "sent" ? "added" : "not_sent";
    }
    if (decidedAt !== undefined) card.decided_at = decidedAt;
    this.updated(card);
  }

  /** The outcome the engine sends on the card as it stands now. */
  outcome(id: string): CardOutcome {
    const card = this.cards.get(id);
    if (!card) throw new Error(`no card ${id}`);
    return engineOutcome(card, this.kept.get(id) ?? NOTHING_KEPT);
  }

  /** Nobody answered the card in time: Atlas withdrew it after `waited` seconds (30 minutes, or
   * 10 for a card about the user's Mac), and keeps that it expired. */
  expire(id: string, waited = 1800): void {
    this.withdraw(id, { drafts: null, ending: { kind: "expired", waited } });
  }

  /** The user's new message in the card's chat cancelled it before anyone answered it. */
  cancelByNewMessage(id: string): void {
    this.withdraw(id, { drafts: null, ending: { kind: "new_message" } });
  }

  /** The user's Save to Drafts kept the email in `mailbox`'s Drafts instead of sending it. */
  savedToDrafts(id: string, mailbox = "Gmail"): void {
    const card = this.cards.get(id);
    if (!card) throw new Error(`no card ${id}`);
    this.kept.set(id, { drafts: { mailbox }, ending: null });
    Object.assign(card, { status: "dismissed", decided_by: "pressed", problem: null });
    this.updated(card);
  }

  private withdraw(id: string, kept: Kept): void {
    const card = this.cards.get(id);
    if (!card) throw new Error(`no card ${id}`);
    this.kept.set(id, kept);
    Object.assign(card, { status: "dismissed", decided_by: null, problem: null });
    this.updated(card);
  }

  /** The card's send waits out `provider`'s rate limit until `retryAt` (Unix seconds), as an
   * approval.update says while it is still sending. */
  rateLimit(id: string, provider: string, retryAt: number): void {
    const card = this.cards.get(id);
    if (!card) throw new Error(`no card ${id}`);
    Object.assign(card, { status: "sending", rate_limited: { provider, retry_at: retryAt } });
    this.updated(card);
  }

  /** A spend card ends as `status`, with what it did so far (`outcome`) and why it stopped. */
  settleSpend(
    id: string,
    status: ApprovalStatus,
    outcome: SpendOutcome | null,
    problem: string | null = null,
  ): void {
    this.settlePart(id, "spend", status, problem, { outcome });
  }

  /** A cost card that runs an app's action ends as `status`, with what it did (`outcome`) or
   * why not. */
  settleAppAction(
    id: string,
    status: ApprovalStatus,
    outcome: AppActionOutcome | null,
    problem: string | null = null,
  ): void {
    this.settlePart(id, "app_action", status, problem, { outcome });
  }

  /** An app's launch card ends as `status`, with what it did (`outcome`) or why not. */
  settleAppLaunch(
    id: string,
    status: ApprovalStatus,
    outcome: AppLaunchOutcome | null,
    problem: string | null = null,
  ): void {
    this.settlePart(id, "app_launch", status, problem, { outcome });
  }

  /** A Finance card ends as `status`, with what the app says (`outcome`) or why not. */
  settleFinance(
    id: string,
    status: ApprovalStatus,
    outcome: string | null,
    problem: string | null = null,
  ): void {
    this.settlePart(id, "finance", status, problem, { outcome });
  }

  /** A purchase card moves as Link and the checkout say: its status, the purchase's own changes
   * (its status line, what the site said) and why it ended. */
  movePurchase(
    id: string,
    status: ApprovalStatus,
    changes: Partial<FinancePurchase>,
    problem: string | null = null,
  ): void {
    const card = this.cards.get(id);
    if (!card?.purchase) throw new Error(`no purchase card ${id}`);
    Object.assign(card, { status, problem });
    Object.assign(card.purchase, changes);
    this.updated(card);
  }

  /** A campaign card ends as `status`, with what Instantly says now (`outcome`) or why not. */
  settleCampaign(
    id: string,
    status: ApprovalStatus,
    outcome: string | null,
    problem: string | null = null,
  ): void {
    this.settlePart(id, "campaign", status, problem, { outcome });
  }

  /** Every approval.* method, answered as the engine answers it. */
  protected readonly cardHandlers: { [M in CardMethod]: Handler<M> } = {
    "approval.editing": ({ editing }, { answer }) =>
      answer({ held_for_seconds: editing ? this.editingHoldSeconds : 0 }),
    "approval.list": ({ set_aside, include_recent }, { answer }) =>
      answer({
        cards: [...this.cards.values()]
          .filter((card) => {
            // A stuck card waits for the user as a pending one does, and is set aside alike.
            const waits = card.status === "pending" || (card.status === "failed" && !!card.stuck);
            if (set_aside) return waits && FakeCardAttention.aside(card);
            if (FakeCardAttention.aside(card)) return false;
            return waits || (!!include_recent && card.status !== "pending");
          })
          .sort((a, b) => b.proposed_at - a.proposed_at)
          .map((card) => structuredClone(card)),
      }),
    "approval.decision_status": ({ decision_id }, { answer }) => {
      const previous = this.acceptedDecisions.get(decision_id);
      const card = previous ? this.cards.get(previous.cardId) : null;
      answer({ card: card ? structuredClone(card) : null });
    },
    "approval.decide": (params, { answer: respond, refuse }) => {
      const { approval_id, decision, edits, by, decision_id, expected_revision = 1 } = params;
      const request = JSON.stringify({ approval_id, decision, edits, by, expected_revision });
      const previous = decision_id ? this.acceptedDecisions.get(decision_id) : null;
      if (previous) {
        if (previous.request !== request)
          return refuse({
            code: RPC_ERROR_CODES.INVALID_PARAMS,
            message: CARD_REFUSALS.anotherDecision,
          });
        const card = this.cards.get(previous.cardId);
        if (card) return respond({ card: structuredClone(card) });
      }
      const answer = (result: ApprovalDecideResult) => {
        if (decision_id) this.acceptedDecisions.set(decision_id, { cardId: approval_id, request });
        respond(result);
      };
      const card = this.cards.get(approval_id);
      if (this.decisionRefusal)
        return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: this.decisionRefusal });
      if (!card)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: `No approval card '${approval_id}'.`,
        });
      // As the engine: a card that didn't go is tried again as approved, or dismissed, still failed.
      if (card.status === "failed" && card.stuck && decision !== "approve") {
        if (decision === "try_again") {
          const unsigned = this.passkeys.refusal(card, params.passkey);
          if (unsigned) return refuse(unsigned);
        }
        if (decision === "try_again") Object.assign(card, { status: "sending", problem: null });
        else this.attention.failedOff.add(card.id);
        card.stuck = false;
        answer({ card: structuredClone(card) });
        return this.updated(card);
      }
      // As the engine: an expired chat card's rule saved for next time, by a click alone; nothing
      // runs, the card stays expired.
      if (decision === "always_allow_next_time") {
        if (by !== "pressed")
          return refuse({
            code: RPC_ERROR_CODES.NEEDS_A_CLICK,
            message: CARD_REFUSALS.needsAClick,
          });
        if (card.allow_next_time !== "offered")
          return refuse({
            code: RPC_ERROR_CODES.INVALID_PARAMS,
            message: CARD_REFUSALS.notOffered,
          });
        card.allow_next_time = "saved";
        answer({ card: structuredClone(card) });
        return this.updated(card);
      }
      const refusal = this.decideRefusal(card, params);
      if (refusal) {
        refuse(refusal);
        // As the engine: a decision on a version the window no longer showed, refused, is followed
        // by the card as it stands, so the window shows the new version with no reload.
        if (refusal.message === CARD_REFUSALS.changed)
          this.publish(card.session_id, "approval.update", { card: structuredClone(card) });
        return;
      }
      // As the engine: Allow these recipients rides with the Send until it settles.
      if (params.allow_recipients) card.draft_rule_outcome = "on_send";
      if (decision === "not_now") return answer({ card: this.attention.notNow(card) });
      if (decision === "back_now") return answer({ card: this.attention.backNow(card) });
      this.applyEdits(card, edits);
      // As the engine: an Auto Review card's Always allow runs it as Allow once does.
      card.status = decision === "approve" || decision === "always_allow" ? "sending" : "dismissed";
      card.decided_at = Date.now() / 1000;
      // As the engine: every decision keeps who made it, by a click unless said otherwise, so a
      // held card the user denied reads Denied, not withdrawn by Atlas; sending a website's page
      // themselves (`site_sends`) is a no of theirs too.
      card.decided_by = by ?? "pressed";
      if (decision === "dismiss") this.attention.dismissedApproval(card);
      if (decision === "do_it_myself") this.handOvers.set(card.session_id, card.id);
      answer({ card: structuredClone(card) });
      this.updated(card);
    },
    // As the engine: a card group's one press decides each card still waiting in the first card's
    // group, and leaves the rest as they were, saying why.
    "approval.decide_all": ({ cards, decision }, { answer, refuse }) => {
      // As the contract: one press carries at most 50 cards.
      if (cards.length > 50)
        return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: "Too many cards." });
      const group = this.cards.get(cards[0]?.approval_id ?? "")?.group;
      if (!group)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "This card isn't one of a group: decide it on its own.",
        });
      const decided: ApprovalCard[] = [];
      const left: { approval_id: string; problem: string }[] = [];
      for (const { approval_id } of cards) {
        const card = this.cards.get(approval_id);
        if (!card || card.group !== group || card.status !== "pending") {
          left.push({ approval_id, problem: "This one isn't in the group any more." });
          continue;
        }
        Object.assign(card, {
          status: decision === "approve" ? "sending" : "dismissed",
          decided_at: Date.now() / 1000,
          decided_by: "pressed",
        });
        if (decision === "dismiss") this.attention.dismissedApproval(card);
        decided.push(structuredClone(card));
        this.updated(card);
      }
      answer({ cards: decided, left });
    },
    // As the engine: a reply card's original, its pictures only when asked.
    "approval.original": ({ approval_id, message_id, pictures, quoted }, { answer, refuse }) => {
      const original =
        this.originals.get(message_id ? `${approval_id}:${message_id}` : approval_id) ??
        this.originals.get(approval_id);
      if (!original)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "That card isn't a reply.",
        });
      let page = pictures ? original.page.replace("PICTURE", "SHOWN-PICTURE") : original.page;
      if (!quoted) page = page.replace(/QUOTED.*$/s, "");
      answer({
        ...original,
        page,
        pictures_left_out: pictures ? 0 : original.pictures_left_out,
        has_quoted: !quoted && original.page.includes("QUOTED"),
      });
    },
    "approval.thread": ({ approval_id }, { answer, refuse }) => {
      const messages = this.threads.get(approval_id);
      if (!messages)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "That card isn't a reply.",
        });
      answer({ messages });
    },
    "approval.card_file": ({ approval_id, index }, { answer, refuse }) => {
      const bytes = this.cardFiles.get(`${approval_id}:${index}`);
      if (bytes === undefined)
        return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: "No such file." });
      answer({
        data: btoa(bytes),
        next_offset: bytes.length,
        eof: true,
        size: bytes.length,
        media_type: "application/octet-stream",
      });
    },
    "approval.card_file_text": ({ approval_id, index }, { answer, refuse }) => {
      const words = this.cardWords.get(`${approval_id}:${index}`);
      if (words === undefined)
        return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: "No words in this file." });
      answer({ content: words, truncated: false });
    },
    "approval.card_file_sheets": ({ approval_id, index }, { answer, refuse }) => {
      const sheets = this.cardSheets.get(`${approval_id}:${index}`);
      if (!sheets)
        return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: "Not a spreadsheet." });
      answer({ sheets });
    },
    "approval.card_file_picture": ({ approval_id, index }, { answer, refuse }) => {
      const picture = this.cardPictures.get(`${approval_id}:${index}`);
      if (!picture)
        return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: "Not a picture." });
      answer(picture);
    },
    "approval.picture": ({ approval_id }, { answer, refuse }) => {
      const jpeg = this.pictures.get(approval_id);
      if (!jpeg)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "This card has no picture.",
        });
      answer({ jpeg });
    },
  };

  /** As the engine: an email's, a Slack message's or a text's files at the positions that stay,
   * in its order. */
  /** Every socket hears the card as it stands now, as approval.update. */
  private updated(card: ApprovalCard): void {
    card.state_revision = (card.state_revision ?? 1) + 1;
    this.publish(card.session_id, "approval.update", { card: structuredClone(card) });
  }

  private keepFiles(card: ApprovalCard, edits: ApprovalEdits | null | undefined): void {
    const sends = card.email ?? card.slack ?? card.text_message;
    const kept = edits && "files" in edits ? edits.files : null;
    if (!kept || !sends) return;
    const attached = sends.attached ?? [];
    card.edited ||= kept.length !== attached.length;
    sends.attached = kept.flatMap((position) => attached[position] ?? []);
  }

  private settlePart(
    id: string,
    part: OutcomePart,
    status: ApprovalStatus,
    problem: string | null,
    outcome: object,
  ): void {
    const card = this.cards.get(id);
    const settled = card?.[part];
    if (!card || !settled) throw new Error(`no ${part.replace("_", " ")} card ${id}`);
    Object.assign(card, { status, problem });
    Object.assign(settled, outcome);
    this.updated(card);
  }
}

/** An approval card on its way out: the one wire value with a yes word, a status and a chat. */
function isCardOnTheWire(value: unknown): value is OutcomeCard & { id: string } {
  return (
    typeof value === "object" &&
    value !== null &&
    "id" in value &&
    typeof value.id === "string" &&
    "session_id" in value &&
    "yes_word" in value &&
    typeof value.yes_word === "string" &&
    "status" in value &&
    typeof value.status === "string" &&
    "kind" in value &&
    "summary" in value
  );
}

/** Why the engine refuses a decision on a card already decided (`approvals.already_decided`). */
export const alreadyDecided = (card: Pick<ApprovalCard, "status">): string =>
  card.status === "dismissed" ? CARD_REFUSALS.alreadyDismissed : CARD_REFUSALS.alreadyApproved;
