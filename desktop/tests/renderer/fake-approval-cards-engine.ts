// The fake engine's approval cards: the cards it keeps, how each ends, and the approval.* methods.
import {
  CARD_REFUSALS,
  RPC_ERROR_CODES,
  type AppActionOutcome,
  type AppLaunchOutcome,
  type ApprovalCard,
  type CardLifecycle,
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

  /** Not now, Dismiss and Bring back on the user's cards (fake-card-attention.ts). */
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

  /** A card waits for the user, proposed in `card.session_id` (a Compose press, a chat): the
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
    if (decision === "approve" && by === "spoken" && card.click_only)
      return { code: RPC_ERROR_CODES.NEEDS_A_CLICK, message: CARD_REFUSALS.needsAClick };
    const unsigned = decision === "approve" ? this.passkeys.refusal(card, params.passkey) : null;
    if (unsigned) return unsigned;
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

  private applyEdits(card: ApprovalCard, edits: ApprovalEdits | null | undefined): void {
    const changes = Object.fromEntries(
      Object.entries(edits ?? {}).filter(
        ([field, value]) => field !== "files" && value !== null && value !== undefined,
      ),
    );
    this.keepFiles(card, edits);
    const { body } = card;
    if (body.kind === "browser.send" && edits && "fields" in edits) {
      for (const field of body.browser.fields)
        field.value = edits.fields[field.label] ?? field.value;
      card.edited = Object.keys(edits.fields).length > 0;
    } else if (Object.keys(changes).length) {
      if (body.kind === "crm.change") {
        for (const each of body.crm.changes)
          each.new = (changes[each.field] as string | undefined) ?? each.new;
        body.crm.note = (changes.note as string | undefined) ?? body.crm.note;
      } else if (body.kind === "email.send") Object.assign(body.email, changes);
      else if (body.kind === "calendar.change") Object.assign(body.calendar, changes);
      else if (body.kind === "slack.send") Object.assign(body.slack, changes);
      else if (body.kind === "credits.spend") {
        Object.assign(body.spend, changes);
        body.spend.estimated_credits = body.spend.count * body.spend.credits_each;
      }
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
    linkApp: string | null = null,
  ): void {
    const card = this.cards.get(id);
    if (!card) throw new Error(`no card ${id}`);
    card.status = status;
    card.lifecycle = transitionLifecycle(card.lifecycle, status, {
      problem,
      link,
      linkApp,
      ...(decidedAt !== undefined ? { decidedAt } : {}),
      stuck: status === "failed",
    });
    if (card.draft_rule_outcome === "on_send" && status !== "sending") {
      if (status === "sent") this.keepAllowRule(card);
      card.draft_rule_outcome = status === "sent" ? "added" : "not_sent";
    }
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
    card.status = "dismissed";
    card.lifecycle = {
      status: "dismissed",
      ...(card.lifecycle.status !== "pending" ? { decided_at: card.lifecycle.decided_at } : {}),
      decided_by: "pressed",
      problem: null,
    };
    this.updated(card);
  }

  private withdraw(id: string, kept: Kept): void {
    const card = this.cards.get(id);
    if (!card) throw new Error(`no card ${id}`);
    this.kept.set(id, kept);
    card.status = "dismissed";
    card.lifecycle = {
      status: "dismissed",
      ...(card.lifecycle.status !== "pending" ? { decided_at: card.lifecycle.decided_at } : {}),
      decided_by: null,
      problem: null,
    };
    this.updated(card);
  }

  /** The card's send waits out `provider`'s rate limit until `retryAt` (Unix seconds), as an
   * approval.update says while it is still sending. */
  rateLimit(id: string, provider: string, retryAt: number): void {
    const card = this.cards.get(id);
    if (!card) throw new Error(`no card ${id}`);
    const prev = card.lifecycle;
    card.status = "sending";
    card.lifecycle = {
      ...(prev.status === "sending" ? prev : {}),
      status: "sending",
      ...(prev.status !== "pending"
        ? { decided_at: prev.decided_at, decided_by: prev.decided_by }
        : {}),
      rate_limited: { provider, retry_at: retryAt },
    };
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
    if (card?.body.kind !== "finance.buy") throw new Error(`no purchase card ${id}`);
    card.status = status;
    card.lifecycle = transitionLifecycle(card.lifecycle, status, { problem });
    Object.assign(card.body.purchase, changes);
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
            const waits =
              card.status === "pending" ||
              (card.lifecycle.status === "failed" && !!card.lifecycle.stuck);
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
      if (card.lifecycle.status === "failed" && card.lifecycle.stuck && decision !== "approve") {
        if (decision === "try_again") {
          const unsigned = this.passkeys.refusal(card, params.passkey);
          if (unsigned) return refuse(unsigned);
        }
        if (decision === "try_again") {
          const { decided_at, decided_by } = card.lifecycle;
          card.status = "sending";
          card.lifecycle = {
            status: "sending",
            ...(decided_at !== undefined ? { decided_at } : {}),
            ...(decided_by !== undefined ? { decided_by } : {}),
            problem: null,
          };
        } else {
          this.attention.failedOff.add(card.id);
          card.lifecycle = { ...card.lifecycle, stuck: false };
        }
        answer({ card: structuredClone(card) });
        return this.updated(card);
      }
      if (decision === "always_allow_next_time") {
        if (by !== "pressed")
          return refuse({
            code: RPC_ERROR_CODES.NEEDS_A_CLICK,
            message: CARD_REFUSALS.needsAClick,
          });
        if (card.lifecycle.status !== "dismissed" || card.lifecycle.allow_next_time !== "offered")
          return refuse({
            code: RPC_ERROR_CODES.INVALID_PARAMS,
            message: CARD_REFUSALS.notOffered,
          });
        card.lifecycle = { ...card.lifecycle, allow_next_time: "saved" };
        answer({ card: structuredClone(card) });
        return this.updated(card);
      }
      const refusal = this.decideRefusal(card, params);
      if (refusal) {
        refuse(refusal);
        if (refusal.message === CARD_REFUSALS.changed)
          this.publish(card.session_id, "approval.update", { card: structuredClone(card) });
        return;
      }
      if (params.allow_recipients) card.draft_rule_outcome = "on_send";
      if (decision === "not_now") return answer({ card: this.attention.notNow(card) });
      if (decision === "back_now") return answer({ card: this.attention.backNow(card) });
      this.applyEdits(card, edits);
      const nextStatus =
        decision === "approve" || decision === "always_allow" ? "sending" : "dismissed";
      card.status = nextStatus;
      card.lifecycle = {
        status: nextStatus,
        decided_at: Date.now() / 1000,
        decided_by: by ?? "pressed",
        ...(nextStatus === "sending" && decision === "always_allow"
          ? { always_allowed: true }
          : {}),
      };
      if (decision === "dismiss") this.attention.dismissedApproval(card);
      if (decision === "do_it_myself") this.handOvers.set(card.session_id, card.id);
      answer({ card: structuredClone(card) });
      this.updated(card);
    },
    "approval.decide_all": ({ cards, decision }, { answer, refuse }) => {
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
        const nextStatus = decision === "approve" ? "sending" : "dismissed";
        card.status = nextStatus;
        card.lifecycle = {
          status: nextStatus,
          decided_at: Date.now() / 1000,
          decided_by: "pressed",
        };
        if (decision === "dismiss") this.attention.dismissedApproval(card);
        decided.push(structuredClone(card));
        this.updated(card);
      }
      answer({ cards: decided, left });
    },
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

  private updated(card: ApprovalCard): void {
    card.state_revision = (card.state_revision ?? 1) + 1;
    this.publish(card.session_id, "approval.update", { card: structuredClone(card) });
  }

  private keepFiles(card: ApprovalCard, edits: ApprovalEdits | null | undefined): void {
    const { body } = card;
    const sends =
      body.kind === "email.send"
        ? body.email
        : body.kind === "slack.send"
          ? body.slack
          : body.kind === "imessage.send"
            ? body.text_message
            : null;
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
    const settled =
      card && part in card.body
        ? (card.body as unknown as Record<string, object | undefined>)[part]
        : undefined;
    if (!card || !settled) throw new Error(`no ${part.replace("_", " ")} card ${id}`);
    card.status = status;
    card.lifecycle = transitionLifecycle(card.lifecycle, status, { problem });
    Object.assign(settled, outcome);
    this.updated(card);
  }
}

function transitionLifecycle(
  prev: CardLifecycle,
  status: ApprovalStatus,
  options: {
    problem?: string | null;
    link?: string | null;
    linkApp?: string | null;
    decidedAt?: number;
    stuck?: boolean;
  },
): CardLifecycle {
  const decided_at =
    options.decidedAt !== undefined
      ? options.decidedAt
      : prev.status !== "pending"
        ? prev.decided_at
        : undefined;
  const decided_by = prev.status !== "pending" ? prev.decided_by : undefined;
  const always_allowed =
    prev.status === "sending" || prev.status === "sent" ? prev.always_allowed : undefined;
  const decided = {
    ...(decided_at !== undefined ? { decided_at } : {}),
    ...(decided_by !== undefined ? { decided_by } : {}),
  };
  const always = always_allowed !== undefined ? { always_allowed } : {};
  switch (status) {
    case "pending":
      return { status: "pending" };
    case "sending":
      return {
        status: "sending",
        ...decided,
        problem: options.problem ?? null,
        ...always,
      };
    case "sent":
      return {
        status: "sent",
        ...decided,
        link: options.link ?? (prev.status === "sent" ? (prev.link ?? null) : null),
        link_app: options.linkApp ?? (prev.status === "sent" ? (prev.link_app ?? null) : null),
        ...always,
      };
    case "failed": {
      const stuck = options.stuck ?? (prev.status === "failed" ? prev.stuck : undefined);
      return {
        status: "failed",
        ...decided,
        problem: options.problem ?? null,
        ...(stuck !== undefined ? { stuck } : {}),
      };
    }
    case "unknown":
      return {
        status: "unknown",
        ...decided,
        problem: options.problem ?? null,
      };
    case "dismissed":
      return {
        status: "dismissed",
        ...decided,
        problem: options.problem ?? null,
      };
  }
}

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
    "lifecycle" in value &&
    typeof value.lifecycle === "object" &&
    value.lifecycle !== null &&
    "kind" in value &&
    "summary" in value
  );
}

/** Why the engine refuses a decision on a card already decided (`approvals.already_decided`). */
export const alreadyDecided = (card: Pick<ApprovalCard, "status">): string =>
  card.status === "dismissed" ? CARD_REFUSALS.alreadyDismissed : CARD_REFUSALS.alreadyApproved;
