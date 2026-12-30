// Settings › Vault's sealed payment cards: masked list rows and write-only add/edit window.
import { Icon } from "../../components/icon";
import { useState } from "react";
import type { VaultPaymentCard, WalletKind } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { savePaymentCard, updatePaymentCard } from "../../api/engine-vault";
import { ModalField, ModalFields } from "../../components/modal";
import { Button } from "../../components/ui/button";
import { Segmented } from "./settings-parts";
import { VAULT_ROW, VaultModal } from "./vault-parts";

export const paymentCardName = (card: VaultPaymentCard) =>
  card.nickname || `${card.brand} ···· ${card.last4}`;

function formatExpiry(month: number, year: number): string {
  return `${String(month).padStart(2, "0")}/${String(year).slice(-2)}`;
}

function parseExpiry(raw: string): { month: number; year: number } | null {
  const match = /^(\d{1,2})\s*\/\s*(\d{2}|\d{4})$/.exec(raw.trim());
  if (!match?.[1] || !match[2]) return null;
  const month = Number.parseInt(match[1], 10);
  const yearRaw = Number.parseInt(match[2], 10);
  const year = match[2].length === 2 ? 2000 + yearRaw : yearRaw;
  if (month < 1 || month > 12 || year < 2024 || year > 2100) return null;
  return { month, year };
}

export function PaymentCardRow({
  card,
  offline,
  onEdit,
  onRemove,
}: {
  card: VaultPaymentCard;
  offline: boolean;
  onEdit: () => void;
  onRemove: () => void;
}) {
  const walletLabel = card.wallet_kind === "shop_pay" ? "Shop Pay" : "Saved card";
  const summary = `${card.brand} ···· ${card.last4} · Exp ${formatExpiry(card.expiry_month, card.expiry_year)} · ${walletLabel}`;
  const billing = [card.billing_postal_code, card.billing_country].filter(Boolean).join(" · ");
  const holderLine = [card.cardholder_name, billing].filter(Boolean).join(" · ");
  return (
    <li aria-label={paymentCardName(card)} className={VAULT_ROW}>
      <Icon name="card" className="flex-none text-ink-2" />
      <span className="flex min-w-[180px] flex-1 flex-col gap-0.5">
        {card.nickname ? (
          <>
            <b className="font-medium">{card.nickname}</b>
            <span className="text-faint text-ink-2">{summary}</span>
          </>
        ) : (
          <b className="font-medium">{summary}</b>
        )}
        {holderLine && <span className="text-faint text-ink-2">{holderLine}</span>}
        {card.hint && (
          <span className="mt-0.5 inline-flex w-fit items-center rounded-[6px] bg-paper px-2 py-0.5 text-faint text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
            When to use: {card.hint}
          </span>
        )}
      </span>
      <span className="flex flex-wrap items-center gap-1">
        <Button size="sm" variant="quiet" disabled={offline} onClick={onEdit}>
          Edit
        </Button>
        <Button size="sm" variant="ghost" disabled={offline} onClick={onRemove}>
          Remove
        </Button>
      </span>
    </li>
  );
}

export function PaymentCardModal({
  saved,
  onClose,
}: {
  saved: { id: string; card: VaultPaymentCard } | null;
  onClose: () => void;
}) {
  const engine = useEngine();
  // Never prefill stored PAN or CVC on edit; blank fields preserve sealed secrets server-side.
  const [number, setNumber] = useState("");
  const [expiry, setExpiry] = useState(
    saved ? formatExpiry(saved.card.expiry_month, saved.card.expiry_year) : "",
  );
  const [cvc, setCvc] = useState("");
  const [cardholderName, setCardholderName] = useState(saved?.card.cardholder_name ?? "");
  const [billingPostalCode, setBillingPostalCode] = useState(saved?.card.billing_postal_code ?? "");
  const [billingCountry, setBillingCountry] = useState(saved?.card.billing_country ?? "US");
  const [walletKind, setWalletKind] = useState<WalletKind>(saved?.card.wallet_kind ?? "card");
  const [nickname, setNickname] = useState(saved?.card.nickname ?? "");
  const [hint, setHint] = useState(saved?.card.hint ?? "");

  const parsedExpiry = parseExpiry(expiry);
  const digits = number.replace(/\D/g, "");
  const cvcDigits = cvc.replace(/\D/g, "");
  const country = billingCountry.trim().toUpperCase();
  const holder = cardholderName.trim();

  const numberReady = saved
    ? digits.length === 0 || (digits.length >= 12 && digits.length <= 19)
    : digits.length >= 12 && digits.length <= 19;
  const cvcReady = saved
    ? cvcDigits.length === 0 || (cvcDigits.length >= 3 && cvcDigits.length <= 4)
    : cvcDigits.length >= 3 && cvcDigits.length <= 4;
  const ready = Boolean(parsedExpiry && holder && country.length === 2 && numberReady && cvcReady);

  const labelForDone =
    nickname.trim() || (saved ? paymentCardName(saved.card) : `card ending ${digits.slice(-4)}`);

  return (
    <VaultModal
      title={saved ? `Edit ${paymentCardName(saved.card)}` : "New payment card"}
      ready={ready}
      write={() => {
        if (!parsedExpiry) throw new Error("Enter a valid expiry month and year (MM/YY).");
        if (saved) {
          return updatePaymentCard(engine, {
            id: saved.id,
            card: {
              ...(digits ? { number: digits } : {}),
              ...(cvcDigits ? { cvc: cvcDigits } : {}),
              expiry_month: parsedExpiry.month,
              expiry_year: parsedExpiry.year,
              cardholder_name: holder,
              billing_postal_code: billingPostalCode.trim(),
              billing_country: country,
              wallet_kind: walletKind,
              nickname: nickname.trim(),
              hint: hint.trim(),
            },
          });
        }
        return savePaymentCard(engine, {
          number: digits,
          cvc: cvcDigits,
          expiry_month: parsedExpiry.month,
          expiry_year: parsedExpiry.year,
          cardholder_name: holder,
          billing_postal_code: billingPostalCode.trim(),
          billing_country: country,
          wallet_kind: walletKind,
          nickname: nickname.trim(),
          hint: hint.trim(),
        });
      }}
      done={`Saved ${labelForDone} in your Vault.`}
      onClose={onClose}
    >
      <ModalFields>
        <ModalField
          label="Card number"
          wide
          type="password"
          autoComplete="off"
          inputMode="numeric"
          placeholder={saved ? `···· ${saved.card.last4} (leave blank to keep)` : "Card number"}
          value={number}
          onChange={(event) => setNumber(event.target.value)}
        />
        <ModalField
          label="Expiry (MM/YY)"
          placeholder="08/28"
          autoComplete="off"
          value={expiry}
          onChange={(event) => setExpiry(event.target.value)}
        />
        <ModalField
          label="CVC"
          type="password"
          autoComplete="off"
          inputMode="numeric"
          placeholder={saved ? "Saved (leave blank to keep)" : "3 or 4 digits"}
          value={cvc}
          onChange={(event) => setCvc(event.target.value)}
        />
        <ModalField
          label="Cardholder name"
          wide
          autoComplete="off"
          placeholder="Sam Rivera"
          value={cardholderName}
          onChange={(event) => setCardholderName(event.target.value)}
        />
        <ModalField
          label="Billing ZIP"
          autoComplete="off"
          placeholder="94107"
          value={billingPostalCode}
          onChange={(event) => setBillingPostalCode(event.target.value)}
        />
        <ModalField
          label="Country"
          autoComplete="off"
          maxLength={2}
          placeholder="US"
          value={billingCountry}
          onChange={(event) => setBillingCountry(event.target.value.toUpperCase())}
        />
      </ModalFields>
      <div className="flex flex-none flex-col gap-1.5">
        <span className="label">Wallet kind</span>
        <Segmented
          label="Wallet kind"
          value={walletKind}
          size="sm"
          options={[
            { value: "card", label: "Saved card" },
            { value: "shop_pay", label: "Shop Pay" },
          ]}
          onChange={setWalletKind}
        />
      </div>
      <ModalField
        label="Nickname"
        placeholder="Personal Visa"
        value={nickname}
        onChange={(event) => setNickname(event.target.value)}
      />
      <ModalField
        label="When to use"
        placeholder="Everyday shopping and travel"
        value={hint}
        onChange={(event) => setHint(event.target.value)}
      />
    </VaultModal>
  );
}
