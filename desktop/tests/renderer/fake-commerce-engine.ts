// Default FakeEngine handlers for agentic commerce, wallet switching, and Vault payment cards.
import type { Handler } from "./fake-approval-cards-engine";

export type CommerceMethods =
  | "vault.save_payment_card"
  | "vault.update_payment_card"
  | "approval.select_wallet"
  | "cart.list"
  | "cart.add"
  | "cart.update"
  | "cart.remove"
  | "cart.clear"
  | "cart.checkout"
  | "commerce.list"
  | "commerce.watch_create"
  | "commerce.watch_toggle"
  | "commerce.watch_delete"
  | "commerce.delivery_upsert";

export const commerceHandlers: { [M in CommerceMethods]: Handler<M> } = {
  "vault.save_payment_card": (_params, { refuse }) =>
    refuse({ code: -32000, message: "Not mocked in unit test." }),
  "vault.update_payment_card": (_params, { refuse }) =>
    refuse({ code: -32000, message: "Not mocked in unit test." }),
  "approval.select_wallet": (_params, { refuse }) =>
    refuse({ code: -32000, message: "Not mocked in unit test." }),
  "cart.list": ({ session_id }, { answer }) => answer({ session_id, total_count: 0, groups: [] }),
  "cart.add": ({ session_id }, { answer }) => answer({ session_id, total_count: 0, groups: [] }),
  "cart.update": (_params, { answer }) => answer({ session_id: "", total_count: 0, groups: [] }),
  "cart.remove": (_params, { answer }) => answer({ session_id: "", total_count: 0, groups: [] }),
  "cart.clear": ({ session_id }, { answer }) => answer({ session_id, total_count: 0, groups: [] }),
  "cart.checkout": ({ session_id }, { answer }) =>
    answer({ cart: { session_id, total_count: 0, groups: [] }, prompt: "" }),
  "commerce.list": (_params, { answer }) =>
    answer({
      deliveries: [],
      watches: [],
      monthly_savings_minor: 0,
      monthly_savings_display: "$0.00",
    }),
  "commerce.watch_create": (_params, { refuse }) =>
    refuse({ code: -32000, message: "Not mocked in unit test." }),
  "commerce.watch_toggle": (_params, { refuse }) =>
    refuse({ code: -32000, message: "Not mocked in unit test." }),
  "commerce.watch_delete": ({ watch_id }, { answer }) => answer({ deleted: watch_id }),
  "commerce.delivery_upsert": (_params, { refuse }) =>
    refuse({ code: -32000, message: "Not mocked in unit test." }),
};
