// Rich visual product card and carousel under Atlas replies using Brand Book v6.6 tokens.
import { useStore } from "@nanostores/react";
import { useQueryClient } from "@tanstack/react-query";
import { atom } from "nanostores";
import { use, useId, useRef, useState } from "react";
import type {
  CartAddParams,
  ProductCard,
  ProductOffer,
  ProductSpec,
  ProductVariant,
  WatchCreateParams,
} from "../../../contract/generated";
import { reason } from "../../../shared/engine-client";
import { useOptionalCommerceApi } from "../../api/engine-commerce";
import { CardFrame, CardHeading } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button, buttonVariants } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { cartQueryKey } from "../../store/cart";
import { ChatContext } from "../session/chat-context";

const NO_CHAT = atom<{ sessionId: string | null }>({ sessionId: null });
const SAFE_DATA_IMAGE = /^data:image\/(?:png|jpeg|jpg|webp|gif|avif);base64,[A-Za-z0-9+/=]+$/i;
const HEX_COLOR = /^#[0-9a-fA-F]{3,8}$/;
const CURRENCY_BY_SYMBOL: Record<string, string> = { $: "USD", "€": "EUR", "£": "GBP" };

function safeImageDataUrl(value: string | undefined): string | null {
  const trimmed = value?.trim() ?? "";
  return SAFE_DATA_IMAGE.test(trimmed) ? trimmed : null;
}

function safeColorHex(value: string | undefined): string | undefined {
  const trimmed = value?.trim() ?? "";
  return HEX_COLOR.test(trimmed) ? trimmed : undefined;
}

function parsePriceMinor(price: string | undefined): number {
  if (!price) return 0;
  const cleaned = price.replace(/,/g, "");
  const match = /(\d+(?:\.\d{1,2})?)/.exec(cleaned);
  if (!match?.[1]) return 0;
  const numeric = Number.parseFloat(match[1]);
  return Number.isFinite(numeric) ? Math.round(numeric * 100) : 0;
}

function inferCurrency(price: string | undefined): string {
  const trimmed = price?.trim() ?? "";
  for (const [symbol, code] of Object.entries(CURRENCY_BY_SYMBOL)) {
    if (trimmed.startsWith(symbol)) return code;
  }
  return "USD";
}

function domainFromUrl(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
}

function monogramOf(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) return "PR";
  if (words.length === 1) return (words[0] ?? "").slice(0, 2).toUpperCase();
  return `${words[0]?.[0] ?? ""}${words[1]?.[0] ?? ""}`.toUpperCase();
}

export function ProductRichCard({
  card,
  sessionId,
  onAddToCart,
  onNotify,
}: {
  card: ProductCard;
  sessionId?: string | null | undefined;
  onAddToCart?: ((params: CartAddParams) => Promise<void> | void) | undefined;
  onNotify?: ((params: WatchCreateParams) => Promise<void> | void) | undefined;
}) {
  const commerce = useOptionalCommerceApi();
  const queries = useQueryClient();
  const chatStores = use(ChatContext);
  const chatSessionId = useStore(chatStores?.chat.$chat ?? NO_CHAT).sessionId;
  const effectiveSessionId = sessionId ?? chatSessionId;

  const [prevCard, setPrevCard] = useState(card);
  const [selectedVariantIdx, setSelectedVariantIdx] = useState(0);
  const [offersOpen, setOffersOpen] = useState(false);
  const [specsOpen, setSpecsOpen] = useState(false);
  const [adding, setAdding] = useState(false);
  const [notifying, setNotifying] = useState(false);
  const [watchedKeys, setWatchedKeys] = useState<string[]>([]);

  if (prevCard !== card) {
    setPrevCard(card);
    setSelectedVariantIdx(0);
    setOffersOpen(false);
    setSpecsOpen(false);
  }

  const offersId = useId();
  const specsId = useId();

  const rich = card.rich ?? null;
  const variants: readonly ProductVariant[] = rich?.variants ?? [];
  const offers: readonly ProductOffer[] = rich?.offers ?? [];
  const specs: readonly ProductSpec[] = rich?.specs ?? [];
  const activeVariant = variants[selectedVariantIdx] ?? null;

  const activePrice = activeVariant?.price || card.price;
  const activeUrl = activeVariant?.url || card.url;
  const inStock =
    activeVariant?.in_stock !== undefined
      ? activeVariant.in_stock
      : (rich?.in_stock ??
        (card.availability ? !/out of stock|unavailable/i.test(card.availability) : true));
  const imageUrl = activeVariant?.image_data_url
    ? safeImageDataUrl(activeVariant.image_data_url)
    : safeImageDataUrl(rich?.image_data_url);
  const originalPrice =
    rich?.original_price && rich.original_price !== activePrice ? rich.original_price : null;
  const unitPriceMinor = parsePriceMinor(activePrice);
  const originalPriceMinor = parsePriceMinor(rich?.original_price);
  const currency = inferCurrency(activePrice);

  const watchKey = `${activeVariant?.label ?? ""}:${activeUrl}:${inStock ? "drop" : "restock"}`;
  const isWatching = watchedKeys.includes(watchKey);
  const watchEligible = !inStock || unitPriceMinor > 0;

  const handleAddToCart = async () => {
    if (!inStock || adding) return;
    if (!onAddToCart && (!commerce || !effectiveSessionId)) {
      toast("Open a chat to add items to your cart.");
      return;
    }
    const params: CartAddParams = {
      session_id: effectiveSessionId ?? "",
      store_name: card.seller,
      store_domain: rich?.store_domain || domainFromUrl(activeUrl) || card.seller.toLowerCase(),
      product_name: card.name,
      variant_label: activeVariant?.label ?? "",
      product_url: activeUrl,
      unit_price_minor: unitPriceMinor,
      currency,
      quantity: 1,
      original_price_minor: originalPriceMinor,
      image_data_url: imageUrl ?? "",
    };
    setAdding(true);
    const work = onAddToCart
      ? Promise.resolve(onAddToCart(params))
      : commerce && effectiveSessionId
        ? commerce.addToCart(params).then((updated) => {
            queries.setQueryData(cartQueryKey(effectiveSessionId), updated);
          })
        : Promise.resolve();
    const res = await attempt(work);
    setAdding(false);
    if (!res.ok) {
      toast(reason(res.error));
      return;
    }
    toast(`Added ${card.name} to cart.`);
  };

  const handleNotify = async () => {
    if (isWatching || notifying) return;
    if (!onNotify && !commerce) {
      toast("Engine connection is not ready.");
      return;
    }
    const params: WatchCreateParams = {
      kind: inStock ? "price_drop" : "restock",
      title: activeVariant ? `${card.name} (${activeVariant.label})` : card.name,
      merchant: card.seller,
      product_url: activeUrl,
      ...(effectiveSessionId ? { session_id: effectiveSessionId } : {}),
      current_price_minor: unitPriceMinor,
      target_price_minor: inStock ? Math.max(0, Math.round(unitPriceMinor * 0.9)) : unitPriceMinor,
      currency,
    };
    setNotifying(true);
    const work: Promise<unknown> = onNotify
      ? Promise.resolve(onNotify(params))
      : commerce
        ? commerce.createWatch(params)
        : Promise.resolve();
    const res = await attempt(work);
    setNotifying(false);
    if (!res.ok) {
      toast(reason(res.error));
      return;
    }
    setWatchedKeys((prev) => (prev.includes(watchKey) ? prev : [...prev, watchKey]));
  };

  const hasSpecsOrAbout = Boolean(rich?.about) || specs.length > 0;
  const ratingLabel =
    card.rating === null
      ? null
      : rich?.rating_count
        ? `Rated ${card.rating} (${rich.rating_count.toLocaleString("en-US")})`
        : `Rated ${card.rating}`;

  return (
    <CardFrame label={card.name}>
      <div className="flex min-w-0 items-start gap-3.5">
        <ProductThumb imageUrl={imageUrl} name={card.name} seller={card.seller} />
        <div className="flex min-w-0 flex-1 flex-col gap-1.5">
          <div className="flex flex-wrap items-center gap-1.5 text-faint">
            <span className="font-medium text-ink-2 select-text">{card.seller}</span>
            {rich?.badge && (
              <span className="rounded-full bg-paper-3 px-2 py-0.5 font-medium text-ink-2 select-none">
                {rich.badge}
              </span>
            )}
            <span
              className={cn(
                "rounded-full px-2 py-0.5 font-medium select-none",
                inStock
                  ? "bg-paper-2 text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
                  : "bg-paper-3 text-ink-2",
              )}
            >
              {inStock ? card.availability || "In stock" : "Out of stock"}
            </span>
          </div>

          <CardHeading>{card.name}</CardHeading>

          <div className="flex flex-wrap items-baseline gap-2">
            <span className="text-title font-bold text-ink tabular-nums select-text">
              {activePrice}
            </span>
            {originalPrice && (
              <s className="text-meta text-ink-3 tabular-nums select-text">{originalPrice}</s>
            )}
            {rich?.savings_label && (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-save-soft px-2 py-0.5 text-faint font-medium text-ink shadow-[inset_0_0_0_1px_var(--color-save-line)] tabular-nums select-none">
                <span aria-hidden="true" className="inline-block size-[7px] rounded-full bg-save" />
                <span>{rich.savings_label}</span>
              </span>
            )}
          </div>

          {(ratingLabel || rich?.review_summary) && (
            <p className="m-0 text-meta text-ink-3 select-text">
              {[ratingLabel, rich?.review_summary].filter(Boolean).join(" · ")}
            </p>
          )}
        </div>
      </div>

      {variants.length > 0 && (
        <div
          role="group"
          aria-label="Product variants"
          className="flex flex-wrap items-center gap-1.5 pt-0.5 select-none"
        >
          {variants.map((variant, idx) => {
            const selected = idx === selectedVariantIdx;
            const swatchColor = safeColorHex(variant.color_hex);
            const variantInStock = variant.in_stock ?? true;
            return (
              <button
                key={`${variant.label}-${idx}`}
                type="button"
                data-raw="chip"
                aria-pressed={selected}
                onClick={() => setSelectedVariantIdx(idx)}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-faint font-medium transition-colors",
                  selected
                    ? "bg-ink text-paper-2 shadow-(--shadow-sheet)"
                    : "bg-paper text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair)] hover:bg-paper-3 hover:text-ink",
                  !variantInStock && !selected && "opacity-75",
                )}
              >
                {swatchColor && (
                  <span
                    aria-hidden="true"
                    className="size-2.5 flex-none rounded-full border border-hair"
                    style={{ backgroundColor: swatchColor }}
                  />
                )}
                <span>{variant.label}</span>
                {!variantInStock && <span className="text-ink-3">(Out)</span>}
              </button>
            );
          })}
        </div>
      )}

      {(offers.length > 0 || hasSpecsOrAbout) && (
        <div className="flex flex-col gap-1.5 border-t border-hair-2 pt-2 text-meta">
          {offers.length > 0 && (
            <div>
              <button
                type="button"
                aria-expanded={offersOpen}
                aria-controls={offersId}
                onClick={() => setOffersOpen((was) => !was)}
                className="flex w-fit items-center gap-1 font-medium text-ink-2 select-none hover:text-ink"
              >
                <span>Where to buy ({offers.length})</span>
                <Icon
                  name="down"
                  size="s"
                  className={cn(
                    "flex-none transition-transform motion-reduce:transition-none",
                    offersOpen && "rotate-180",
                  )}
                />
              </button>
              <ul
                id={offersId}
                hidden={!offersOpen}
                className="m-0 mt-1.5 flex list-none flex-col gap-1.5 rounded-inset bg-paper p-2.5"
              >
                {offers.map((offer, idx) => (
                  <li
                    key={`${offer.seller}-${idx}`}
                    className="flex flex-wrap items-center justify-between gap-2 text-meta"
                  >
                    <div className="flex min-w-0 flex-wrap items-center gap-1.5 select-text">
                      <span className="font-medium text-ink">{offer.seller}</span>
                      {offer.delivery && <span className="text-ink-3">· {offer.delivery}</span>}
                      {offer.note && <span className="text-ink-3">· {offer.note}</span>}
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-ink tabular-nums select-text">
                        {offer.price}
                      </span>
                      <span
                        className={cn(
                          "rounded-full px-2 py-0.5 text-faint font-medium select-none",
                          offer.in_stock === false
                            ? "bg-paper-3 text-ink-2"
                            : "bg-paper-2 text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)]",
                        )}
                      >
                        {offer.in_stock === false ? "Out of stock" : "In stock"}
                      </span>
                      {offer.url && (
                        <a
                          href={offer.url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-faint text-ink underline underline-offset-[3px] select-none"
                        >
                          Visit
                        </a>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {hasSpecsOrAbout && (
            <div>
              <button
                type="button"
                aria-expanded={specsOpen}
                aria-controls={specsId}
                onClick={() => setSpecsOpen((was) => !was)}
                className="flex w-fit items-center gap-1 font-medium text-ink-2 select-none hover:text-ink"
              >
                <span>Specs &amp; about</span>
                <Icon
                  name="down"
                  size="s"
                  className={cn(
                    "flex-none transition-transform motion-reduce:transition-none",
                    specsOpen && "rotate-180",
                  )}
                />
              </button>
              <div
                id={specsId}
                hidden={!specsOpen}
                className="mt-1.5 flex flex-col gap-2 rounded-inset bg-paper p-2.5 text-meta text-ink-2 select-text"
              >
                {rich?.about && <p className="m-0 leading-[1.45]">{rich.about}</p>}
                {specs.length > 0 && (
                  <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
                    {specs.map((spec) => (
                      <div key={spec.label} className="contents">
                        <dt className="text-ink-3">{spec.label}</dt>
                        <dd className="m-0 text-ink">{spec.value}</dd>
                      </div>
                    ))}
                  </dl>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      <div className="mt-0.5 flex flex-wrap items-center gap-2 border-t border-hair-2 pt-2.5 select-none">
        <Button
          type="button"
          variant="primary"
          size="sm"
          disabled={!inStock || adding}
          onClick={() => void handleAddToCart()}
        >
          {adding ? "Adding…" : "Add to cart"}
        </Button>

        {watchEligible &&
          (isWatching ? (
            <span
              role="status"
              className="inline-flex items-center gap-1.5 rounded-full bg-paper-2 px-2.5 py-1 text-faint font-medium text-ink shadow-[inset_0_0_0_1px_var(--color-hair)]"
            >
              <Icon name="check" size="xs" />
              Watching in Routines
            </span>
          ) : (
            <Button
              type="button"
              variant="quiet"
              size="sm"
              disabled={notifying}
              onClick={() => void handleNotify()}
            >
              {notifying ? "Saving…" : "Notify me"}
            </Button>
          ))}

        <a
          href={activeUrl}
          target="_blank"
          rel="noreferrer"
          className={buttonVariants({ variant: "quiet", size: "sm", className: "ml-auto" })}
        >
          Open
        </a>
      </div>
    </CardFrame>
  );
}

function ProductThumb({
  imageUrl,
  name,
  seller,
}: {
  imageUrl: string | null;
  name: string;
  seller: string;
}) {
  if (imageUrl) {
    return (
      <img
        src={imageUrl}
        alt={name}
        className="size-20 flex-none rounded-[10px] border border-hair-2 bg-paper object-cover select-none"
      />
    );
  }
  return (
    <span
      aria-hidden="true"
      className="grid size-20 flex-none place-items-center rounded-[10px] border border-hair-2 bg-paper text-title font-medium text-ink-2 select-none"
    >
      {monogramOf(seller || name)}
    </span>
  );
}

export function ProductCarousel({
  cards,
  sessionId,
  onAddToCart,
  onNotify,
}: {
  cards: readonly ProductCard[];
  sessionId?: string | null | undefined;
  onAddToCart?: ((params: CartAddParams) => Promise<void> | void) | undefined;
  onNotify?: ((params: WatchCreateParams) => Promise<void> | void) | undefined;
}) {
  const [activeIndex, setActiveIndex] = useState(0);
  const trackRef = useRef<HTMLDivElement>(null);

  if (cards.length === 0) return null;
  const first = cards[0];
  if (cards.length === 1 && first) {
    return (
      <ProductRichCard
        card={first}
        sessionId={sessionId}
        onAddToCart={onAddToCart}
        onNotify={onNotify}
      />
    );
  }

  const clamped = Math.min(activeIndex, cards.length - 1);
  const stepTo = (next: number) => {
    const target = Math.max(0, Math.min(cards.length - 1, next));
    setActiveIndex(target);
    const child = trackRef.current?.children.item(target);
    if (child instanceof HTMLElement && typeof child.scrollIntoView === "function") {
      child.scrollIntoView({ behavior: "smooth", inline: "start", block: "nearest" });
    }
  };

  return (
    <section aria-label="Product choices" className="flex min-w-0 flex-col gap-2">
      <div className="flex items-center justify-between gap-2 px-0.5 select-none">
        <span className="text-faint font-medium text-ink-3 tabular-nums">
          {clamped + 1} of {cards.length} products
        </span>
        <div className="flex items-center gap-1">
          <Button
            type="button"
            variant="quiet"
            size="icon-sm"
            aria-label="Previous product"
            disabled={clamped <= 0}
            onClick={() => stepTo(clamped - 1)}
          >
            <Icon name="chevl" size="s" />
          </Button>
          <Button
            type="button"
            variant="quiet"
            size="icon-sm"
            aria-label="Next product"
            disabled={clamped >= cards.length - 1}
            onClick={() => stepTo(clamped + 1)}
          >
            <Icon name="chev" size="s" />
          </Button>
        </div>
      </div>
      <div ref={trackRef} className="flex snap-x snap-mandatory gap-3 overflow-x-auto pb-1">
        {cards.map((card, idx) => (
          <div key={`${card.url}-${idx}`} className="min-w-[300px] max-w-[380px] flex-1 snap-start">
            <ProductRichCard
              card={card}
              sessionId={sessionId}
              onAddToCart={onAddToCart}
              onNotify={onNotify}
            />
          </div>
        ))}
      </div>
    </section>
  );
}
