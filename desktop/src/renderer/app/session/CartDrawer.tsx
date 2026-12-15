// 14-day store-grouped chat shopping cart drawer with quantity, removal, and checkout actions.
import { useState } from "react";
import type { CartItem, CartStoreGroup } from "../../../contract/generated";
import { reason } from "../../../shared/engine-client";
import { Drawer } from "../../components/drawer";
import { Icon } from "../../components/icon";
import { Empty, Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useSessionCart } from "../../store/cart";

const SAFE_DATA_IMAGE = /^data:image\/(?:png|jpeg|jpg|webp|gif|avif);base64,[A-Za-z0-9+/=]+$/i;

function safeImageDataUrl(value: string | undefined): string | null {
  const trimmed = value?.trim() ?? "";
  return SAFE_DATA_IMAGE.test(trimmed) ? trimmed : null;
}

function monogramOf(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) return "IT";
  if (words.length === 1) return (words[0] ?? "").slice(0, 2).toUpperCase();
  return `${words[0]?.[0] ?? ""}${words[1]?.[0] ?? ""}`.toUpperCase();
}

export function CartDrawer({
  sessionId,
  open,
  onClose,
  onCheckoutPrompt,
}: {
  sessionId: string | null;
  open: boolean;
  onClose: () => void;
  onCheckoutPrompt?: ((prompt: string) => void) | undefined;
}) {
  const {
    cart,
    groups,
    loading,
    error,
    refresh,
    updateItem,
    removeItem,
    clearCart,
    checkoutStore,
  } = useSessionCart(open ? sessionId : null);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  if (!open) return null;

  const runAction = async (key: string, work: () => Promise<void>) => {
    setBusyKey(key);
    const res = await attempt(work());
    setBusyKey(null);
    if (!res.ok) toast(reason(res.error));
  };

  const count = cart.total_count;
  const sub =
    count > 0
      ? `14-day chat cart · ${count} ${count === 1 ? "item" : "items"}`
      : "Items stay in this chat for 14 days";

  return (
    <Drawer
      title="Cart"
      sub={<span className="text-faint text-ink-3">{sub}</span>}
      onClose={onClose}
      foot={
        groups.length > 0 ? (
          <>
            <Button
              type="button"
              variant="ghost"
              disabled={busyKey !== null}
              onClick={() => void runAction("clear", () => clearCart().then(() => undefined))}
            >
              Clear cart
            </Button>
            <Button type="button" variant="quiet" onClick={onClose} className="ml-auto">
              Close
            </Button>
          </>
        ) : (
          <Button type="button" variant="quiet" onClick={onClose} className="ml-auto">
            Close
          </Button>
        )
      }
    >
      {loading ? (
        <Skeleton rows={3} />
      ) : error ? (
        <Empty inline title={reason(error)}>
          <Button type="button" variant="ghost" size="sm" onClick={refresh}>
            Try again
          </Button>
        </Empty>
      ) : groups.length === 0 ? (
        <Empty inline title="Your cart is empty">
          <p className="m-0 text-meta text-ink-3">
            Products you add from this chat are grouped by store for 14 days.
          </p>
        </Empty>
      ) : (
        <div className="flex flex-col gap-4">
          {groups.map((group) => (
            <StoreCartSection
              key={group.store_domain}
              group={group}
              busy={busyKey !== null}
              onUpdateQty={(itemId, quantity) =>
                void runAction(`qty:${itemId}`, () =>
                  updateItem(itemId, quantity).then(() => undefined),
                )
              }
              onRemove={(itemId) =>
                void runAction(`rm:${itemId}`, () => removeItem(itemId).then(() => undefined))
              }
              onCheckout={(cancel) =>
                void runAction(`co:${group.store_domain}`, async () => {
                  const res = await checkoutStore(group.store_domain, cancel);
                  if (!cancel && res.prompt) onCheckoutPrompt?.(res.prompt);
                })
              }
            />
          ))}
        </div>
      )}
    </Drawer>
  );
}

function StoreCartSection({
  group,
  busy,
  onUpdateQty,
  onRemove,
  onCheckout,
}: {
  group: CartStoreGroup;
  busy: boolean;
  onUpdateQty: (itemId: string, quantity: number) => void;
  onRemove: (itemId: string) => void;
  onCheckout: (cancel: boolean) => void;
}) {
  const items = group.items ?? [];
  return (
    <section
      aria-label={group.store_name}
      className="flex flex-col rounded-sheet bg-paper shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
    >
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-hair-2 px-4 py-3">
        <div className="flex min-w-0 flex-col gap-0.5">
          <h3 className="m-0 text-body font-medium text-ink">{group.store_name}</h3>
          <span className="text-faint text-ink-3">
            {group.store_domain} · {group.item_count} {group.item_count === 1 ? "item" : "items"}
          </span>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-body font-bold text-ink tabular-nums">
            {group.subtotal_display}
          </span>
          {group.checking_out ? (
            <Button
              type="button"
              size="sm"
              variant="quiet"
              disabled={busy}
              onClick={() => onCheckout(true)}
            >
              Cancel checkout
            </Button>
          ) : (
            <Button
              type="button"
              size="sm"
              variant="save"
              disabled={busy || items.length === 0}
              onClick={() => onCheckout(false)}
            >
              Checkout
            </Button>
          )}
        </div>
      </header>
      {group.checking_out && (
        <div
          role="status"
          className="border-b border-hair-2 bg-paper-2 px-4 py-2 text-faint font-medium text-ink"
        >
          Checkout in progress
        </div>
      )}
      <ul className="m-0 flex list-none flex-col divide-y divide-hair-2 p-0">
        {items.map((item) => (
          <CartItemRow
            key={item.id}
            item={item}
            busy={busy}
            onUpdateQty={onUpdateQty}
            onRemove={onRemove}
          />
        ))}
      </ul>
    </section>
  );
}

function CartItemRow({
  item,
  busy,
  onUpdateQty,
  onRemove,
}: {
  item: CartItem;
  busy: boolean;
  onUpdateQty: (itemId: string, quantity: number) => void;
  onRemove: (itemId: string) => void;
}) {
  const imageUrl = safeImageDataUrl(item.image_data_url);
  const qty = item.quantity ?? 1;
  const daysLeft = item.days_remaining ?? 14;
  return (
    <li aria-label={item.product_name} className="flex items-start gap-3 px-4 py-3">
      {imageUrl ? (
        <img
          src={imageUrl}
          alt={item.product_name}
          className="size-12 flex-none rounded-[10px] border border-hair-2 bg-paper-2 object-cover"
        />
      ) : (
        <span
          aria-hidden="true"
          className="grid size-12 flex-none place-items-center rounded-[10px] border border-hair-2 bg-paper-2 text-meta font-medium text-ink-2"
        >
          {monogramOf(item.product_name)}
        </span>
      )}
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <a
              href={item.product_url}
              target="_blank"
              rel="noreferrer"
              className="text-body font-medium text-ink hover:underline [overflow-wrap:anywhere]"
            >
              {item.product_name}
            </a>
            {item.variant_label && (
              <p className="m-0 text-faint text-ink-3">{item.variant_label}</p>
            )}
          </div>
          <span className="flex-none text-meta font-bold text-ink tabular-nums">
            {item.line_total_display || item.price_display}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-faint text-ink-3">
          <span>
            {daysLeft} {daysLeft === 1 ? "day" : "days"} left
          </span>
          {item.savings_display && (
            <span className="inline-flex items-center gap-1 rounded-full bg-save-soft px-2 py-0.5 font-medium text-ink shadow-[inset_0_0_0_1px_var(--color-save-line)]">
              <span aria-hidden="true" className="size-[7px] rounded-full bg-save" />
              {item.savings_display}
            </span>
          )}
        </div>

        <div className="mt-1 flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex items-center gap-1.5">
            <Button
              type="button"
              size="icon-xs"
              variant="quiet"
              aria-label={`Decrease quantity for ${item.product_name}`}
              disabled={busy || qty <= 0}
              onClick={() => onUpdateQty(item.id, qty - 1)}
            >
              <Icon name="minus" size="xs" />
            </Button>
            <span
              aria-label={`Quantity for ${item.product_name}`}
              className="min-w-6 text-center text-meta font-medium text-ink tabular-nums"
            >
              {qty}
            </span>
            <Button
              type="button"
              size="icon-xs"
              variant="quiet"
              aria-label={`Increase quantity for ${item.product_name}`}
              disabled={busy || qty >= 99}
              onClick={() => onUpdateQty(item.id, qty + 1)}
            >
              <Icon name="plus" size="xs" />
            </Button>
          </div>
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={busy}
            onClick={() => onRemove(item.id)}
          >
            Remove
          </Button>
        </div>
      </div>
    </li>
  );
}
