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
    { kind: "written"; receipt: string } | { kind: "changed" | "unavailable" | "uncertain" }
  >;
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
  clipboard: Pick<ClipboardPort, "writeText">;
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
 * nothing was written and no card shows, as Atlas can't check this field. */
type Finished = "typed" | "kept" | "unverified";
/** `said`: the user's own words that no field is known to have, kept until they are dealt with. */
type Card = Step & { app: string; id: string; owner: string; said?: string };

const CHECK = "Check the app before trying again.";
const NO_FIELD = "No verified text field. Copy the words to keep them.";
const SELECTED = "Too much is selected to replace safely. Nothing was changed.";
const LEFT = "Copied your last words. Press ⌘V.";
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
    if (!press) return "kept";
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

  /** Another press is taking the capsule. Words no field took go to the clipboard, as Dictate
   * leaves them wherever it can't type. Only the user, or a sign-out, throws them away. */
  keepWords(): void {
    const card = this.card;
    if (!card?.said || card.owner !== this.ports.identity()) return;
    void this.ports.clipboard.writeText(card.said).catch(() => undefined);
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
    this.ports.escape.disarm();
    this.ports.tab?.disarm();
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

  private show(owner: string, app: string, step: Step, said?: string): Card {
    clearTimeout(this.timer);
    const card: Card = { ...step, id: randomUUID(), app, owner, ...(said && { said }) };
    this.card = card;
    const ms = step.stage === "restored" ? 2500 : step.stage === "undo" ? 15000 : 60000;
    this.timer = setTimeout(() => {
      if (this.card === card) this.expire(card);
    }, ms);
    this.arm();
    if (card.stage === "review") this.ports.tab?.arm(() => void this.act(card.id, "accept"));
    else this.ports.tab?.disarm();
    this.ports.capsule.show(display(card));
    return card;
  }

  private expire(card: Card): void {
    if (!card.said || !this.current(card)) return this.close();
    const job = this.show(
      card.owner,
      card.app,
      { stage: "working", notice: "Copying…" },
      card.said,
    );
    void this.ports.clipboard.writeText(card.said).then(
      () => {
        if (this.current(job)) this.retire({ kind: "notice", text: LEFT });
      },
      () => {
        // Nowhere else to put them, so they stay where they are.
        if (this.current(job) && card.said)
          this.hold(card.owner, card.app, card.said, "Couldn't copy. Your words are kept here.");
      },
    );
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
    if (result.kind === "unavailable" && spoken) {
      this.close();
      return "unverified";
    }
    if (result.kind === "uncertain")
      this.show(owner, app, { stage: "uncertain", text, notice: CHECK }, said);
    else
      this.show(
        owner,
        app,
        { stage: "held", text, notice: result.kind === "changed" ? MOVED : NO_FIELD },
        said,
      );
    this.ports.capsule.cue("error");
    return "kept";
  }
}
