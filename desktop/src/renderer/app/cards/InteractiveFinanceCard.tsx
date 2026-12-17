// Interactive spending breakdown card with up to 5 category filters and multi-currency accuracy.
import { useState } from "react";
import type { FinanceSpendCard } from "../../../contract/generated";
import { CardFrame, CardHeading, CardSub } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { Button, buttonVariants } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { said, useCardChatAction } from "./card-chat-action";

const MAX_CATEGORY_FILTERS = 5;
const INITIAL_TRANSACTIONS = 6;

const BAR_TONES = [
  "bg-ink",
  "bg-ink-2",
  "bg-ink-3",
  "bg-ink-4",
  "bg-ink/75",
  "bg-ink-2/75",
  "bg-ink-3/75",
  "bg-ink-4/75",
] as const;

interface CurrencyFormatterEntry {
  formatter: Intl.NumberFormat;
  divisor: number;
}

const FORMATTER_CACHE = new Map<string, CurrencyFormatterEntry | null>();

interface SpendCategoryItem {
  id: string;
  name: string;
  amount_minor: number;
  transaction_count: number;
  color_index?: number | undefined;
}

interface SpendTransactionItem {
  merchant: string;
  category_id: string;
  amount_minor: number;
  currency?: string | undefined;
  date: string;
  account?: string | null | undefined;
}

function currencyEntry(rawCurrency: string | undefined): CurrencyFormatterEntry | null {
  const code = (rawCurrency?.trim() || "USD").toUpperCase();
  const cached = FORMATTER_CACHE.get(code);
  if (cached !== undefined) return cached;
  try {
    const formatter = new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: code,
    });
    const fractionDigits = formatter.resolvedOptions().maximumFractionDigits ?? 2;
    const entry: CurrencyFormatterEntry = {
      formatter,
      divisor: 10 ** fractionDigits,
    };
    FORMATTER_CACHE.set(code, entry);
    return entry;
  } catch {
    FORMATTER_CACHE.set(code, null);
    return null;
  }
}

/**
 * Formats minor currency units using ISO 4217 precision (0 decimals for JPY, 2 for USD).
 */
export function formatMinor(amountMinor: number, currency?: string | undefined): string {
  const safeMinor = Number.isFinite(amountMinor) ? Math.round(amountMinor) : 0;
  const entry = currencyEntry(currency);
  if (entry) {
    return entry.formatter.format(safeMinor / entry.divisor);
  }
  const code = (currency?.trim() || "USD").toUpperCase();
  return `${(safeMinor / 100).toFixed(2)} ${code}`;
}

function toneClass(index: number): string {
  return BAR_TONES[Math.abs(index) % BAR_TONES.length] ?? "bg-ink";
}

function defaultSelection(
  categories: readonly SpendCategoryItem[],
  preferred: readonly string[] | undefined,
): string[] {
  const validIds = new Set(categories.map((cat) => cat.id));
  const seeded: string[] = [];
  for (const id of preferred ?? []) {
    if (validIds.has(id) && !seeded.includes(id)) {
      seeded.push(id);
      if (seeded.length === MAX_CATEGORY_FILTERS) break;
    }
  }
  if (seeded.length > 0) return seeded;
  return categories.slice(0, MAX_CATEGORY_FILTERS).map((cat) => cat.id);
}

/**
 * Interactive spending breakdown card with up to 5 active category filters and transaction ledger.
 */
export function InteractiveFinanceCard({ card }: { card: FinanceSpendCard }) {
  const primaryCurrency = card.currency ?? "USD";
  const categories: readonly SpendCategoryItem[] = card.categories ?? [];
  const transactions: readonly SpendTransactionItem[] = card.transactions ?? [];
  const sources = card.sources ?? [];
  const initialIds = defaultSelection(categories, card.default_selected_categories);

  const [prevCard, setPrevCard] = useState(card);
  const [selectedIds, setSelectedIds] = useState<string[]>(() => initialIds);
  const [limitReached, setLimitReached] = useState(false);
  const [showAllTransactions, setShowAllTransactions] = useState(false);
  const { sendPrompt } = useCardChatAction();

  if (prevCard !== card) {
    setPrevCard(card);
    setSelectedIds(initialIds);
    setLimitReached(false);
    setShowAllTransactions(false);
  }

  const activeSet = new Set(selectedIds);
  const categoryNameById = new Map(categories.map((cat) => [cat.id, cat.name]));
  const activeCategories = categories
    .filter((cat) => activeSet.has(cat.id))
    .slice()
    .sort((left, right) => right.amount_minor - left.amount_minor);

  const filteredTotalMinor =
    categories.length > 0
      ? activeCategories.reduce((sum, cat) => sum + cat.amount_minor, 0)
      : card.total_minor;
  const filteredTransactions =
    categories.length > 0
      ? transactions.filter((tx) => activeSet.has(tx.category_id))
      : transactions;
  const filteredTxnCount =
    transactions.length > 0
      ? filteredTransactions.length
      : activeCategories.reduce((sum, cat) => sum + cat.transaction_count, 0);
  const topCategory = activeCategories[0] ?? null;
  const maxCategoryAmount = activeCategories.reduce(
    (max, cat) => Math.max(max, cat.amount_minor),
    0,
  );

  const isModified =
    selectedIds.length !== initialIds.length || selectedIds.some((id) => !initialIds.includes(id));
  const visibleTransactions = showAllTransactions
    ? filteredTransactions
    : filteredTransactions.slice(0, INITIAL_TRANSACTIONS);
  const sourcesText = sources.length > 0 ? sources.join(", ") : null;

  const toggleCategory = (id: string) => {
    if (selectedIds.includes(id)) {
      if (selectedIds.length <= 1) return;
      setSelectedIds(selectedIds.filter((entry) => entry !== id));
      setLimitReached(false);
      return;
    }
    if (selectedIds.length >= MAX_CATEGORY_FILTERS) {
      setLimitReached(true);
      return;
    }
    setSelectedIds([...selectedIds, id]);
    setLimitReached(false);
  };

  const resetFilters = () => {
    setSelectedIds(initialIds);
    setLimitReached(false);
  };

  const askAboutSpend = () => {
    const activeNames = activeCategories.map((cat) => cat.name);
    const categoryPart = activeNames.length > 0 ? ` across ${activeNames.join(", ")}` : "";
    const totalLabel = formatMinor(filteredTotalMinor, primaryCurrency);
    sendPrompt(
      `Analyze ${card.title} (${card.period})${categoryPart} totaling ${totalLabel}`,
      "Ask about this spend",
    );
  };

  return (
    <CardFrame label={card.title} compact>
      <div className="flex min-w-0 flex-col gap-3">
        <div className="flex min-w-0 items-start justify-between gap-3">
          <div className="flex min-w-0 items-start gap-2.5">
            <span
              aria-hidden="true"
              className="grid size-9 flex-none place-items-center rounded-[10px] border border-hair-2 bg-paper text-ink-2 select-none"
            >
              <Icon name="finance" size="s" />
            </span>
            <div className="flex min-w-0 flex-col gap-0.5">
              <span className="text-faint text-ink-3 select-none">Spending</span>
              <CardHeading>{card.title}</CardHeading>
              <CardSub>{said(card.period, sourcesText)}</CardSub>
            </div>
          </div>
          <div className="flex flex-none flex-col items-end gap-0.5">
            <span className="text-title font-medium text-ink tabular-nums select-text">
              {formatMinor(filteredTotalMinor, primaryCurrency)}
            </span>
            <span className="text-faint text-ink-3 tabular-nums select-text">
              {said(
                `${filteredTxnCount} ${filteredTxnCount === 1 ? "transaction" : "transactions"}`,
                topCategory ? `Top: ${topCategory.name}` : null,
              )}
            </span>
          </div>
        </div>

        {categories.length > 0 && (
          <div className="flex flex-col gap-2">
            {categories.length > 1 && (
              <div className="flex flex-wrap items-center justify-between gap-2 select-none">
                <span className="text-faint text-ink-3 tabular-nums">
                  {selectedIds.length} of {MAX_CATEGORY_FILTERS} filters active
                </span>
                {isModified && (
                  <Button type="button" variant="ghost" size="sm" onClick={resetFilters}>
                    Reset filters
                  </Button>
                )}
              </div>
            )}

            <div
              role="group"
              aria-label="Spending categories"
              className="flex flex-wrap gap-1.5 select-none"
            >
              {categories.map((cat, index) => {
                const isSelected = activeSet.has(cat.id);
                return (
                  <button
                    key={cat.id}
                    type="button"
                    data-raw="chip"
                    aria-pressed={isSelected}
                    onClick={() => toggleCategory(cat.id)}
                    className={cn(
                      "inline-flex items-center gap-1.5 rounded-[10px] border px-2.5 py-1 text-faint font-medium transition-colors",
                      isSelected
                        ? "border-ink bg-ink text-paper"
                        : "border-hair bg-paper text-ink hover:bg-paper-3",
                    )}
                  >
                    <span
                      aria-hidden="true"
                      className={cn(
                        "inline-block size-1.5 flex-none rounded-full",
                        isSelected ? "bg-paper" : toneClass(cat.color_index ?? index),
                      )}
                    />
                    <span>{cat.name}</span>
                  </button>
                );
              })}
            </div>

            {limitReached && (
              <p
                role="status"
                className="m-0 rounded-[10px] border border-hair bg-paper px-2.5 py-1.5 text-faint text-ink-2 select-none"
              >
                Up to 5 categories can be compared at once.
              </p>
            )}
          </div>
        )}

        {activeCategories.length > 0 && (
          <div
            role="list"
            aria-label="Category breakdown"
            className="flex flex-col gap-2 rounded-[10px] border border-hair-2 bg-paper p-2.5"
          >
            {activeCategories.map((cat, index) => {
              const barPct =
                maxCategoryAmount > 0
                  ? Math.max(4, Math.round((cat.amount_minor / maxCategoryAmount) * 100))
                  : 0;
              const sharePct =
                filteredTotalMinor > 0
                  ? Math.round((cat.amount_minor / filteredTotalMinor) * 100)
                  : 0;
              return (
                <div key={cat.id} role="listitem" className="flex flex-col gap-1">
                  <div className="flex items-baseline justify-between gap-2 text-faint select-text">
                    <span className="min-w-0 truncate font-medium text-ink">{cat.name}</span>
                    <span className="flex flex-none items-baseline gap-2 tabular-nums">
                      <span className="text-ink-3">{sharePct}%</span>
                      <span className="font-medium text-ink">
                        {formatMinor(cat.amount_minor, primaryCurrency)}
                      </span>
                    </span>
                  </div>
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-paper-3 select-none">
                    <div
                      className={cn(
                        "h-full rounded-full transition-all",
                        toneClass(cat.color_index ?? index),
                      )}
                      style={{ width: `${barPct}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {filteredTransactions.length > 0 && (
          <div className="flex flex-col gap-2">
            <div
              role="list"
              aria-label="Filtered transactions"
              className="flex flex-col divide-y divide-hair-2 rounded-[10px] border border-hair-2 bg-paper"
            >
              {visibleTransactions.map((tx, index) => {
                const categoryName = categoryNameById.get(tx.category_id) ?? tx.category_id;
                return (
                  <div
                    key={`${tx.merchant}-${tx.date}-${index}`}
                    role="listitem"
                    className="flex min-w-0 items-center justify-between gap-3 px-3 py-2 select-text"
                  >
                    <div className="flex min-w-0 flex-col gap-0.5">
                      <span className="truncate text-meta font-medium text-ink">{tx.merchant}</span>
                      <span className="truncate text-faint text-ink-3">
                        {said(categoryName, tx.date, tx.account)}
                      </span>
                    </div>
                    <span className="flex-none text-meta font-medium text-ink tabular-nums">
                      {formatMinor(tx.amount_minor, tx.currency ?? primaryCurrency)}
                    </span>
                  </div>
                );
              })}
            </div>

            {filteredTransactions.length > INITIAL_TRANSACTIONS && (
              <div className="select-none">
                <Button
                  type="button"
                  variant="quiet"
                  size="sm"
                  aria-expanded={showAllTransactions}
                  onClick={() => setShowAllTransactions((open) => !open)}
                >
                  {showAllTransactions
                    ? "Show fewer"
                    : `Show all ${filteredTransactions.length} transactions`}
                </Button>
              </div>
            )}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-1.5 select-none">
          <Button type="button" variant="quiet" size="sm" onClick={askAboutSpend}>
            Ask about this spend
          </Button>
          {card.url && (
            <a
              href={card.url}
              target="_blank"
              rel="noreferrer"
              className={buttonVariants({ variant: "quiet", size: "sm" })}
            >
              Open
            </a>
          )}
        </div>
      </div>
    </CardFrame>
  );
}
