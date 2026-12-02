// The fake engine's saved-login rows, as atlas/api/saved_logins.py carries them out, kept as asked
// cards (`fake-asked-cards.ts`): a run's
// browser_fill or password_manager step shows a row (`show`, published as `saved_login.card`) and
// settles it (`settle`); a Vault login on a website it isn't saved for asks first (`ask`). Allow
// fills it (filling, then filled) and Don't allow declines it, each carrying the chat on once;
// every press is kept in `pressed`.
import {
  RPC_ERROR_CODES,
  type SavedLoginRow,
  type SavedLoginState,
} from "../../src/contract/generated";
import { FakeAskedCards } from "./fake-asked-cards";
import type { FakeEngine } from "./fake-engine";

type Handlers = FakeEngine["handlers"];
type Method = "saved_login.list" | "saved_login.allow" | "saved_login.decline";

export class FakeSavedLogins {
  private readonly asked: FakeAskedCards<SavedLoginRow>;
  /** Every chat's rows, oldest first. */
  get rows(): SavedLoginRow[] {
    return this.asked.cards;
  }
  /** Each Allow and Don't allow, by row. */
  readonly pressed: { row_id: string; press: "allow" | "decline" }[] = [];

  constructor(private readonly engine: FakeEngine) {
    this.asked = new FakeAskedCards((row) =>
      engine.publish(row.session_id, "saved_login.card", { row }),
    );
  }

  /** A step started filling `row`, or asked about it (at its `asked_at`, else a fixed moment). */
  show(row: Omit<SavedLoginRow, "asked_at"> & { asked_at?: number }): SavedLoginRow {
    return this.asked.ask({ asked_at: 1_791_550_000, ...row });
  }

  /** A fill settled. */
  settle(rowId: string, state: SavedLoginState, reason = ""): void {
    const row = this.asked.find(rowId);
    if (!row) throw new Error(`No saved-login row ${rowId}.`);
    this.change(row, state, reason);
  }

  private change(row: SavedLoginRow, state: SavedLoginState, reason = ""): SavedLoginRow {
    row.state = state;
    row.reason = reason;
    row.settled_at = state === "filling" ? null : 1_791_550_060;
    return this.asked.changed(row);
  }

  readonly handlers: Pick<Handlers, Method> = {
    "saved_login.list": ({ session_id }, { answer }) => answer({ rows: this.asked.of(session_id) }),
    "saved_login.allow": ({ row_id }, { answer, refuse }) => {
      const row = this.asking(row_id);
      if (!row) return refuse(NO_LONGER);
      this.pressed.push({ row_id, press: "allow" });
      row.saved_for = [...(row.saved_for ?? []), row.site];
      this.change(row, "filling");
      answer({ row: this.change(row, "filled") });
      this.engine.repReplied(row.session_id, "Allow.");
    },
    "saved_login.decline": ({ row_id }, { answer, refuse }) => {
      const row = this.asking(row_id);
      if (!row) return refuse(NO_LONGER);
      this.pressed.push({ row_id, press: "decline" });
      answer({ row: this.change(row, "declined") });
      this.engine.repReplied(row.session_id, "Don't allow.");
    },
  };

  private asking(rowId: string): SavedLoginRow | undefined {
    return this.asked.find(rowId, (row) => row.state === "asking");
  }
}

const NO_LONGER = {
  code: RPC_ERROR_CODES.INVALID_PARAMS,
  message: "This saved login no longer waits for an answer.",
};
