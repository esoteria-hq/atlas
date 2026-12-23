// A Mac write belongs to the field at key-down. Only a completed edit grants a single Undo.
import { randomUUID } from "node:crypto";
import type { CapsuleAction, CapsuleView } from "../../preload/bridge";
import type { CapsulePort, EscapePort } from "../listening";
import type { ClipboardPort } from "./take";

interface Mac {
  /** `selection`: a field Atlas can check, with more selected than it could put back. */
  captureWriting(): Promise<
    { target: string; app: string; selection: boolean } | "selection" | null
  >;
  writeText(
    target: string,
    text: string,
  ): Promise<
    | { kind: "written"; receipt: string }
    | { kind: "changed" | "unavailable" | "uncertain" | "dropped" }
  >;
  /** Whether the captured field, its text and its caret are still as they were. Uses it up. */
  sameField(target: string): Promise<boolean>;
  undoWriting(receipt: string): Promise<"restored" | "changed" | "uncertain">;
}
type View = Extract<CapsuleView, { kind: "writing" }>;
type Action = Extract<CapsuleAction, { kind: "writing" }>["act"];
interface Ports {
  helper: Mac;
  capsule: CapsulePort;
  escape: EscapePort;
  /** Tab takes a review's main choice, as it takes an Ask Atlas draft. */
  tab?: EscapePort;
  clipboard: Pick<ClipboardPort, "readText" | "writeText">;
  identity(): string | null;
  polish(text: string, app: string): string;
}

type Step =
  | { stage: "review"; target: string; text: string; original?: string; replace: boolean }
  | { stage: "held"; text: string; notice: string }
  | { stage: "working"; notice: string }
  /** `text`: the words that may not have arrived, kept for Copy. An unconfirmed Undo has none. */
  | { stage: "uncertain"; notice: string; text?: string }
  | { stage: "undo"; receipt: string; replace: boolean }
  | { stage: "restored" };
/** `kept`: a card holds the words or asks about them, or the press was given up. `unverified`:
 * nothing was written and no card shows, as Atlas can't check this field.
 * `dropped`: the app took the words and showed none of them, so nothing but a paste goes in. */
type Finished = "typed" | "kept" | "unverified" | "dropped";
/** `said`: the user's own words that no field is known to have, kept until they are dealt with. */
type Card = Step & {
  app: string;
  id: string;
  owner: string;
  said?: string;
  clipboard?: Promise<string | null>;
};

const CHECK = "Check the app before trying again.";
const NO_FIELD = "No verified text field. Copy the words to keep them.";
const SELECTED = "Too much is selected to replace safely. Nothing was changed.";
const LEFT = "Copied your last words. Press ⌘V.";
const DROPPED = "The app didn't take it. Nothing was changed.";
const LATER = "Kept your last words for the next press.";
const EARLIER = "From before. Copy the words to keep them.";
const CARD_MS = 60_000;
/** As long as Tab takes an Ask Atlas draft. */
const TAB_MS = 30_000;
const MOVED = "The field changed. Nothing was inserted.";

function display(card: Card): View {
  const view: View = { kind: "writing", id: card.id, stage: card.stage, app: card.app, text: "" };
  if ("text" in card && card.text) view.text = card.text;
  if ("replace" in card) view.replace = card.replace;
  if ("notice" in card) view.notice = card.notice;
  if ("original" in card) view.original = card.original;
  return view;
}

export class Writing {
  private capture?: { owner: string; field: ReturnType<Mac["captureWriting"]> } | undefined;
  private card: Card | undefined;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private tabTimer: ReturnType<typeof setTimeout> | undefined;
  private visible = false;
  /** Words nobody answered for a minute wait for a press rather than sit on the screen. */
  private afterPress = false;
  /** What Atlas itself last put on the clipboard from here. */
  private copied: string | null = null;
  /** Apps that took a checked edit and dropped it, so only a paste goes in. */
  private readonly drops = new Set<string>();
  /** What earlier cards held as another press took the capsule. */
  private kept: { owner: string; app: string; text: string } | undefined;

  constructor(private readonly ports: Ports) {}

  get active(): boolean {
    return this.card !== undefined;
  }

  begin(): void {
    this.close();
    const owner = this.ports.identity();
    if (owner)
      this.capture = { owner, field: this.ports.helper.captureWriting().catch(() => null) };
  }

  async finish(text: string, app: string | null): Promise<Finished> {
    const press = this.capture;
    if (!press) return "unverified";
    const field = await press.field;
    if (press !== this.capture) return "kept";
    this.capture = undefined;
    if (press.owner !== this.ports.identity()) {
      this.ports.capsule.show({ kind: "hidden" });
      return "kept";
    }
    if (field === "selection") {
      this.hold(press.owner, app ?? "", text, SELECTED);
      return "kept";
    }
    if (app && !field) return "unverified";
    if (!app || !field || field.app !== app) {
      this.hold(press.owner, app ?? "", text, field ? MOVED : NO_FIELD);
      return "kept";
    }
    const polished = this.ports.polish(text, app);
    if (field.selection || polished !== text) {
      this.show(
        press.owner,
        app,
        {
          stage: "review",
          text: polished,
          ...(polished !== text && { original: text }),
          target: field.target,
          replace: field.selection,
        },
        text,
      );
      return "kept";
    }
    const { target } = field;
    if (this.drops.has(app)) {
      const job = this.show(press.owner, app, { stage: "working", notice: "Inserting…" }, text);
      const same = await this.ports.helper.sameField(target).catch(() => false);
      if (!this.current(job)) return "kept";
      if (same) {
        this.close();
        return "dropped";
      }
      this.hold(press.owner, app, text, MOVED);
      return "kept";
    }
    return this.insert({ owner: press.owner, app, target, text, replace: false, spoken: true });
  }

  // An answer must still belong to the sign-in that made the request.
  draftOwner(): string | null {
    return this.ports.identity();
  }

  /** Called only after the user accepts an explicitly insertable Compose draft. */
  async draft(
    owner: string | null,
    target: string,
    text: string,
    app: string,
    replace: boolean,
  ): Promise<void> {
    if (!owner || owner !== this.ports.identity() || !text.trim()) return;
    this.close();
    await this.insert({ owner, app, target, text, replace });
  }

  close(): void {
    this.retire({ kind: "hidden" });
  }

  /** The Mac locks, or the user signs out: nobody else may read or use any of it. */
  forget(): void {
    this.kept = undefined;
    this.close();
  }

  /** What the capsule shows now. Tab is the user's again wherever this card isn't to be seen. */
  shown(view: CapsuleView): void {
    const visible = view.kind === "writing" && view.id === this.card?.id;
    if (visible === this.visible) return;
    this.visible = visible;
    this.syncTab();
  }

  /** The capsule has nothing to show: a card something else covered, else words from before. */
  free(): void {
    const { card, kept } = this;
    if (card) {
      if (!this.visible && this.current(card)) this.ports.capsule.show(display(card), "meeting");
    } else if (kept && !this.capture && !this.afterPress) {
      this.kept = undefined;
      if (kept.owner === this.ports.identity())
        this.show(
          kept.owner,
          kept.app,
          { stage: "held", text: kept.text, notice: EARLIER },
          kept.text,
          "meeting",
        );
    }
  }

  /** The user clicked somewhere else, so Tab is for what they clicked. */
  clickedElsewhere(): void {
    clearTimeout(this.tabTimer);
    this.ports.tab?.disarm();
  }

  private syncTab(): void {
    this.clickedElsewhere();
    const card = this.card;
    if (!this.visible || card?.stage !== "review") return;
    this.ports.tab?.arm(() => void this.act(card.id, "accept"));
    this.tabTimer = setTimeout(() => this.clickedElsewhere(), TAB_MS);
  }

  /** Another press is taking the capsule. Words no field took come back once it is free. Only the
   * user, or a sign-out, throws them away. */
  keepWords(): void {
    this.afterPress = false;
    const card = this.card;
    if (!card?.said || card.owner !== this.ports.identity()) return;
    this.keep(card, card.said);
    this.close();
  }

  private hold(owner: string, app: string, text: string, notice: string): void {
    this.show(owner, app, { stage: "held", text, notice }, text);
    this.ports.capsule.cue("error");
  }

  private retire(view: CapsuleView): void {
    this.capture = undefined;
    if (!this.card) return;
    clearTimeout(this.timer);
    this.card = undefined;
    this.visible = false;
    this.ports.escape.disarm();
    this.clickedElsewhere();
    this.ports.capsule.show(view);
  }

  /** Esc closes a card that asks for something. One that only tells what was done leaves Esc to
   * the app the user is typing in. */
  arm(): void {
    const card = this.card;
    if (!card || card.stage === "undo" || card.stage === "restored") this.ports.escape.disarm();
    else
      this.ports.escape.arm(() => {
        if (this.card === card) this.close();
      });
  }

  async act(id: string, act: Action): Promise<void> {
    const card = this.card;
    if (!card || card.id !== id) return;
    if (act === "close" || !this.current(card)) return this.close();
    const { app, owner } = card;
    if (card.stage === "review" && (act === "accept" || act === "original")) {
      const text = act === "original" ? card.original : card.text;
      const { target, replace, said } = card;
      if (text) await this.insert({ owner, app, target, text, replace, ...(said && { said }) });
    } else if (card.stage === "undo" && act === "undo") {
      const job = this.show(owner, app, { stage: "working", notice: "Restoring…" });
      if (!this.current(job)) return;
      const result = await this.ports.helper.undoWriting(card.receipt).catch(() => "uncertain");
      if (!this.current(job)) return;
      this.show(
        owner,
        app,
        result === "restored"
          ? { stage: "restored" }
          : {
              stage: "uncertain",
              notice:
                result === "changed"
                  ? "The field changed. Atlas left it alone."
                  : "Check the selection before typing.",
            },
      );
    } else if ((card.stage === "held" || card.stage === "uncertain") && act === "copy") {
      const { stage, text, said } = card;
      if (!text) return;
      const job = this.show(owner, app, { stage: "working", notice: "Copying…" });
      if (!this.current(job)) return;
      try {
        await this.ports.clipboard.writeText(text);
        this.copied = text;
        if (this.current(job)) {
          this.retire({ kind: "notice", text: "Copied." });
        }
      } catch {
        if (this.current(job))
          this.show(owner, app, { stage, text, notice: "Couldn't copy." }, said);
      }
    }
  }

  private current(card: Card): boolean {
    if (this.card !== card) return false;
    if (card.owner === this.ports.identity()) return true;
    this.close();
    return false;
  }

  private show(owner: string, app: string, step: Step, said?: string, from?: "meeting"): Card {
    clearTimeout(this.timer);
    const card: Card = { ...step, id: randomUUID(), app, owner };
    if (said) {
      card.said = said;
      card.clipboard = this.clipboardNow();
    }
    this.card = card;
    const ms = step.stage === "restored" ? 2500 : step.stage === "undo" ? 15000 : CARD_MS;
    this.timer = setTimeout(() => {
      if (this.card === card) void this.expire(card);
    }, ms);
    this.arm();
    this.visible = false;
    this.clickedElsewhere();
    this.ports.capsule.show(display(card), from);
    return card;
  }

  /** Nobody dealt with the words, so they go to the clipboard, saying so. Where that would take
   * something the user copied since, or another take's words, or would go unseen, they come back
   * after the next press. The card, and Esc with it, goes either way. */
  private async expire(card: Card): Promise<void> {
    if (!card.said || !this.current(card)) return this.close();
    const [then, now] = await Promise.all([card.clipboard, this.clipboardNow()]);
    if (this.card !== card) return;
    if (this.visible && now && now === then && now !== this.copied) {
      const said = card.said;
      try {
        await this.ports.clipboard.writeText(said);
        this.copied = said;
        if (this.card === card) this.retire({ kind: "notice", text: LEFT });
        return;
      } catch {
        if (this.card !== card) return;
      }
    }
    this.keep(card, card.said);
    this.afterPress = true;
    this.retire({ kind: "notice", text: LATER });
  }

  private clipboardNow(): Promise<string | null> {
    return this.ports.clipboard.readText().catch(() => null);
  }

  private keep({ owner, app }: Card, said: string): void {
    const text = this.kept?.owner === owner ? `${this.kept.text}\n${said}` : said;
    this.kept = { owner, app, text };
  }

  /** `spoken`: words straight from Dictate, which have another way in when this one can't be. */
  private async insert({
    owner,
    app,
    target,
    text,
    replace,
    spoken = false,
    said = spoken ? text : undefined,
  }: {
    owner: string;
    app: string;
    target: string;
    text: string;
    replace: boolean;
    spoken?: boolean;
    said?: string | undefined;
  }): Promise<Finished> {
    const job = this.show(owner, app, { stage: "working", notice: "Inserting…" }, said);
    if (!this.current(job)) return "kept";
    const result = await this.ports.helper
      .writeText(target, text)
      .catch(() => ({ kind: "uncertain" as const }));
    if (!this.current(job)) return "kept";
    if (result.kind === "written") {
      this.show(owner, app, { stage: "undo", receipt: result.receipt, replace });
      this.ports.capsule.cue("success");
      return "typed";
    }
    if (spoken && (result.kind === "unavailable" || result.kind === "dropped")) {
      this.close();
      if (result.kind !== "dropped") return "unverified";
      this.drops.add(app);
      return "dropped";
    }
    if (result.kind === "uncertain")
      this.show(owner, app, { stage: "uncertain", text, notice: CHECK }, said);
    else
      this.show(
        owner,
        app,
        {
          stage: "held",
          text,
          notice:
            result.kind === "changed" ? MOVED : result.kind === "dropped" ? DROPPED : NO_FIELD,
        },
        said,
      );
    this.ports.capsule.cue("error");
    return "kept";
  }
}
