// Settings › Vault Payment Cards: masked list, write-only add/edit drawer, search, remove.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type {
  PaymentCardEdit,
  PaymentCardInput,
  VaultEntry,
  VaultUpdatePaymentCardParams,
} from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, settingsTo } from "./open-main-window";

const SECRET_PAN = "4242555566664242";
const SECRET_CVC = "987";

function seedPaymentEntries(): VaultEntry[] {
  return [
    {
      id: "pc-1",
      kind: "payment_card",
      payment_card: {
        brand: "Visa",
        last4: "4242",
        expiry_month: 8,
        expiry_year: 2028,
        cardholder_name: "Sam Rivera",
        billing_postal_code: "94107",
        billing_country: "US",
        wallet_kind: "shop_pay",
        nickname: "Personal Visa",
        hint: "Everyday shopping and travel",
      },
      created_at: 1_791_558_000,
      updated_at: 1_791_558_000,
    },
    {
      id: "pc-2",
      kind: "payment_card",
      payment_card: {
        brand: "Mastercard",
        last4: "5512",
        expiry_month: 11,
        expiry_year: 2027,
        cardholder_name: "Sam Rivera",
        billing_postal_code: "",
        billing_country: "US",
        wallet_kind: "card",
        nickname: "",
        hint: "",
      },
      created_at: 1_791_558_001,
      updated_at: 1_791_558_001,
    },
  ];
}

async function openVaultCards(entries = seedPaymentEntries()) {
  const engine = new FakeEngine();
  engine.vault.entries.push(...entries);
  const page = await openMainWindow({ engine });
  const section = await settingsTo(page.user, "Vault");
  const nav = await within(section).findByRole("radiogroup", { name: "Vault sections" });
  await page.user.click(within(nav).getByRole("radio", { name: /Cards \d/i }));
  if (entries.length > 0) {
    await screen.findByRole("list", { name: "Payment cards" });
  } else {
    await screen.findByText("No cards yet");
  }
  return page;
}

describe("Settings › Vault Payment Cards", () => {
  it("lists masked card rows without exposing PAN or CVC and handles unreadable cards", async () => {
    const entries: VaultEntry[] = [
      ...seedPaymentEntries(),
      {
        id: "pc-bad",
        kind: "payment_card",
        unreadable: true,
        created_at: 1_791_558_002,
        updated_at: 1_791_558_002,
      },
    ];
    await openVaultCards(entries);

    const list = screen.getByRole("list", { name: "Payment cards" });
    expect(within(list).getByText("Personal Visa")).toBeTruthy();
    expect(within(list).getByText("Visa ···· 4242 · Exp 08/28 · Shop Pay")).toBeTruthy();
    expect(within(list).getByText("Sam Rivera · 94107 · US")).toBeTruthy();
    expect(within(list).getByText("When to use: Everyday shopping and travel")).toBeTruthy();
    expect(within(list).getByText("Mastercard ···· 5512 · Exp 11/27 · Saved card")).toBeTruthy();
    expect(within(list).getByRole("listitem", { name: "Unreadable payment card" })).toBeTruthy();
    expect(within(list).getByText("A payment card Atlas can't open")).toBeTruthy();

    expect(document.body.textContent ?? "").not.toContain(SECRET_PAN);
    expect(document.body.textContent ?? "").not.toContain(SECRET_CVC);
  });

  it("saves a new payment card via vault.save_payment_card with Shop Pay and billing details", async () => {
    const { user, engine } = await openVaultCards([]);
    const savedCalls: PaymentCardInput[] = [];
    engine.handlers["vault.save_payment_card"] = (params, { answer }) => {
      const card = params.card;
      savedCalls.push(card);
      const entry: VaultEntry = {
        id: "pc-new",
        kind: "payment_card",
        payment_card: {
          brand: "Visa",
          last4: card.number.slice(-4),
          expiry_month: card.expiry_month,
          expiry_year: card.expiry_year,
          cardholder_name: card.cardholder_name,
          billing_postal_code: card.billing_postal_code ?? "",
          billing_country: card.billing_country ?? "US",
          wallet_kind: card.wallet_kind ?? "card",
          nickname: card.nickname ?? "",
          hint: card.hint ?? "",
        },
        created_at: 1_791_558_100,
        updated_at: 1_791_558_100,
      };
      engine.vault.entries.push(entry);
      answer(entry);
    };

    await user.click(screen.getByRole("button", { name: "Add a payment card" }));
    const dialog = await screen.findByRole("dialog", { name: "New payment card" });
    const saveBtn = within(dialog).getByRole("button", { name: "Save" }) as HTMLButtonElement;
    expect(saveBtn.disabled).toBe(true);

    const cardNumberInput = within(dialog).getByLabelText("Card number") as HTMLInputElement;
    expect(cardNumberInput.type).toBe("password");
    await user.type(cardNumberInput, SECRET_PAN);
    await user.type(within(dialog).getByLabelText("Expiry (MM/YY)"), "09/29");

    const cvcInput = within(dialog).getByLabelText("CVC") as HTMLInputElement;
    expect(cvcInput.type).toBe("password");
    await user.type(cvcInput, SECRET_CVC);
    await user.type(within(dialog).getByLabelText("Cardholder name"), "Sam Rivera");
    await user.type(within(dialog).getByLabelText("Billing ZIP"), "98101");

    const walletNav = within(dialog).getByRole("radiogroup", { name: "Wallet kind" });
    await user.click(within(walletNav).getByRole("radio", { name: "Shop Pay" }));
    await user.type(within(dialog).getByLabelText("Nickname"), "Travel Visa");
    await user.type(within(dialog).getByLabelText("When to use"), "Flights and hotels");

    expect(saveBtn.disabled).toBe(false);
    await user.click(saveBtn);

    await waitFor(() => expect(savedCalls).toHaveLength(1));
    expect(savedCalls[0]).toMatchObject({
      number: SECRET_PAN,
      cvc: SECRET_CVC,
      expiry_month: 9,
      expiry_year: 2029,
      cardholder_name: "Sam Rivera",
      billing_postal_code: "98101",
      billing_country: "US",
      wallet_kind: "shop_pay",
      nickname: "Travel Visa",
      hint: "Flights and hotels",
    });

    await screen.findByText("Travel Visa");
    expect(screen.getByText("Visa ···· 4242 · Exp 09/29 · Shop Pay")).toBeTruthy();
  });

  it("never prefils PAN or CVC on edit and omits secrets unless explicitly replaced", async () => {
    const { user, engine } = await openVaultCards();
    const editCalls: { id: string; card: PaymentCardEdit }[] = [];
    engine.handlers["vault.update_payment_card"] = (
      params: VaultUpdatePaymentCardParams,
      { answer },
    ) => {
      editCalls.push({ id: params.id, card: params.card });
      const existing = engine.vault.entries.find((e) => e.id === params.id);
      if (existing && existing.payment_card) {
        existing.payment_card = {
          ...existing.payment_card,
          last4: params.card.number ? params.card.number.slice(-4) : existing.payment_card.last4,
          expiry_month: params.card.expiry_month,
          expiry_year: params.card.expiry_year,
          cardholder_name: params.card.cardholder_name,
          billing_postal_code: params.card.billing_postal_code ?? "",
          billing_country: params.card.billing_country ?? "US",
          wallet_kind: params.card.wallet_kind ?? "card",
          nickname: params.card.nickname ?? "",
          hint: params.card.hint ?? "",
        };
        answer(existing);
      }
    };

    const row = screen.getByRole("listitem", { name: "Personal Visa" });
    await user.click(within(row).getByRole("button", { name: "Edit" }));

    const dialog = await screen.findByRole("dialog", { name: "Edit Personal Visa" });
    const numberField = within(dialog).getByLabelText("Card number") as HTMLInputElement;
    const cvcField = within(dialog).getByLabelText("CVC") as HTMLInputElement;
    expect(numberField.value).toBe("");
    expect(cvcField.value).toBe("");
    expect(numberField.placeholder).toContain("4242");

    const nicknameField = within(dialog).getByLabelText("Nickname");
    await user.clear(nicknameField);
    await user.type(nicknameField, "Daily Shop Pay");
    await user.click(within(dialog).getByRole("button", { name: "Save" }));

    await waitFor(() => expect(editCalls).toHaveLength(1));
    const [firstEdit] = editCalls;
    expect(firstEdit && "number" in firstEdit.card).toBe(false);
    expect(firstEdit && "cvc" in firstEdit.card).toBe(false);
    expect(firstEdit?.card.nickname).toBe("Daily Shop Pay");

    // Re-open edit and explicitly replace PAN and CVC
    const updatedRow = await screen.findByRole("listitem", { name: "Daily Shop Pay" });
    await user.click(within(updatedRow).getByRole("button", { name: "Edit" }));
    const dialog2 = await screen.findByRole("dialog", { name: "Edit Daily Shop Pay" });
    await user.type(within(dialog2).getByLabelText("Card number"), "5555444433339999");
    await user.type(within(dialog2).getByLabelText("CVC"), "321");
    await user.click(within(dialog2).getByRole("button", { name: "Save" }));

    await waitFor(() => expect(editCalls).toHaveLength(2));
    const [, secondEdit] = editCalls;
    expect(secondEdit?.card.number).toBe("5555444433339999");
    expect(secondEdit?.card.cvc).toBe("321");
    expect(screen.getByText("Visa ···· 9999 · Exp 08/28 · Shop Pay")).toBeTruthy();
  });

  it("filters cards by search query and removes a card after confirmation", async () => {
    const { user, engine } = await openVaultCards();

    await user.type(screen.getByLabelText("Search vault"), "shop pay");
    expect(screen.getByRole("listitem", { name: "Personal Visa" })).toBeTruthy();
    expect(screen.queryByRole("listitem", { name: /5512/ })).toBeNull();

    const row = screen.getByRole("listitem", { name: "Personal Visa" });
    await user.click(within(row).getByRole("button", { name: "Remove" }));
    const confirm = await screen.findByRole("dialog", { name: "Remove Personal Visa?" });
    await user.click(within(confirm).getByRole("button", { name: "Remove" }));

    await waitFor(() =>
      expect(engine.vault.entries.some((entry) => entry.id === "pc-1")).toBe(false),
    );
  });
});
