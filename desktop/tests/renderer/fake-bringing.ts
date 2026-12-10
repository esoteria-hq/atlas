// Settings › What Atlas brings you as the engine serves it (bringing.*), each change kept in
// `changes`.
import type { BringingPage, RpcMethods } from "../../src/contract/generated";

type Method =
  | "bringing.read"
  | "bringing.set_level"
  | "bringing.set_card_valuation"
  | "bringing.set_automated_alerts"
  | "bringing.set_writing_first"
  | "bringing.add_check"
  | "bringing.remove_check"
  | "bringing.remove_lesson"
  | "bringing.correct_lesson"
  | "bringing.undo"
  | "bringing.set_decision"
  | "bringing.set_webhooks";
type Handlers = {
  [M in Method]: (
    params: RpcMethods[M]["params"],
    exchange: {
      answer(result: RpcMethods[M]["result"]): void;
      refuse(error: { code: number; message: string }): void;
    },
  ) => void;
};

const INVALID_PARAMS = -32602;
const GONE = "That line isn't there any more. Nothing changed.";

export const emptyBringing = (): BringingPage => ({
  level: "balanced",
  hours: null,
  notifications_a_day: null,
  default_notifications_a_day: 10,
  standing_checks: [],
  preferences: [],
  lessons: [],
  week: { brought: 0, seen: 0, acted_on: 0, dismissed: 0 },
  changes: [],
  decision: {
    provider: "auto",
    effective: "llm",
    typesafe_configured: false,
    llm_checks: 0,
  },
  webhooks: {
    hosted: false,
    mode: "auto",
    effective: "off",
    public_url: null,
    relay_url: null,
    relay_token_set: false,
    relay_connected: false,
    restart_needed: false,
  },
  card_valuation: true,
  automated_alerts: false,
});

const DEFAULTS = { quiet: 3, balanced: 10, eager: 20 } as const;

export class FakeBringing {
  page: BringingPage = emptyBringing();
  /** Each change the page asked for, in order, with its params as sent (less the request key). */
  readonly changes: { method: Method; params: unknown }[] = [];

  private now(): BringingPage {
    return structuredClone(this.page);
  }

  readonly handlers: Handlers = {
    "bringing.read": (_params, { answer }) => answer(this.now()),
    "bringing.set_level": (params, { answer }) => {
      this.changes.push({ method: "bringing.set_level", params });
      this.page.level = params.level;
      this.page.default_notifications_a_day = DEFAULTS[params.level];
      answer(this.now());
    },
    "bringing.set_card_valuation": (params, { answer }) => {
      this.changes.push({ method: "bringing.set_card_valuation", params });
      this.page.card_valuation = params.enabled;
      answer(this.now());
    },
    "bringing.set_automated_alerts": (params, { answer }) => {
      this.changes.push({ method: "bringing.set_automated_alerts", params });
      this.page.automated_alerts = params.enabled;
      answer(this.now());
    },
    "bringing.set_writing_first": (params, { answer }) => {
      this.changes.push({ method: "bringing.set_writing_first", params });
      this.page.hours = params.hours;
      this.page.notifications_a_day = params.notifications_a_day;
      answer(this.now());
    },
    "bringing.add_check": (params, { answer }) => {
      this.changes.push({ method: "bringing.add_check", params });
      const area = params.area ?? null;
      // An area holds one check: a new one replaces it.
      if (area)
        this.page.standing_checks = this.page.standing_checks.filter((each) => each.area !== area);
      this.page.standing_checks.push({ check: params.check, area });
      answer(this.now());
    },
    "bringing.remove_check": (params, { answer }) => {
      this.changes.push({ method: "bringing.remove_check", params });
      const area = params.area ?? null;
      this.page.standing_checks = this.page.standing_checks.filter(
        (each) => each.check !== params.check || each.area !== area,
      );
      answer(this.now());
    },
    "bringing.remove_lesson": (params, { answer, refuse }) => {
      this.changes.push({ method: "bringing.remove_lesson", params });
      const lessons = this.page.lessons ?? [];
      const gone = lessons.find((each) => each.words === params.line);
      if (!gone) return refuse({ code: INVALID_PARAMS, message: GONE });
      this.page.lessons = lessons.filter((each) => each !== gone);
      this.page.changes.unshift({
        id: `change-${this.page.changes.length + 1}`,
        at: 1_795_000_000,
        op: "remove",
        by: "page",
        shown: gone.shown,
        was_shown: null,
        why: "",
        undoable: true,
      });
      answer(this.now());
    },
    "bringing.correct_lesson": (params, { answer, refuse }) => {
      this.changes.push({ method: "bringing.correct_lesson", params });
      const lesson = (this.page.lessons ?? []).find((each) => each.words === params.line);
      if (!lesson) return refuse({ code: INVALID_PARAMS, message: GONE });
      lesson.shown = params.words;
      lesson.worded_by_user = true;
      answer(this.now());
    },
    "bringing.undo": (params, { answer }) => {
      this.changes.push({ method: "bringing.undo", params });
      const change = this.page.changes.find((each) => each.id === params.change_id);
      if (change) change.undoable = false;
      answer(this.now());
    },
    "bringing.set_decision": (params, { answer }) => {
      this.changes.push({ method: "bringing.set_decision", params });
      const effective =
        params.provider === "off"
          ? "off"
          : params.provider === "typesafe"
            ? this.page.decision.typesafe_configured
              ? "typesafe"
              : "off"
            : params.provider === "llm"
              ? "llm"
              : this.page.decision.typesafe_configured
                ? "typesafe"
                : "llm";
      this.page.decision = { ...this.page.decision, provider: params.provider, effective };
      answer(this.now());
    },
    "bringing.set_webhooks": (params, { answer }) => {
      this.changes.push({ method: "bringing.set_webhooks", params });
      const tokenSet = params.clear_relay_token
        ? false
        : Boolean(params.relay_token) || this.page.webhooks.relay_token_set;
      const effective =
        params.mode === "off"
          ? "off"
          : params.mode === "direct" || (params.mode === "auto" && params.public_url)
            ? params.public_url
              ? "direct"
              : "off"
            : params.relay_url && tokenSet
              ? "relay"
              : "off";
      this.page.webhooks = {
        ...this.page.webhooks,
        mode: params.mode,
        effective,
        public_url: params.public_url ?? null,
        relay_url: params.relay_url ?? null,
        relay_token_set: tokenSet,
        restart_needed: true,
      };
      answer(this.now());
    },
  };
}
