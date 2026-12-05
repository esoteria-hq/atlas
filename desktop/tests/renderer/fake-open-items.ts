// Atlas's open items behind the renderer's typed engine boundary: `open_item.list` pages them and
// takes an area as the engine does, or answers a refusal instead.
import type { OpenItemView, RpcMethods } from "../../src/contract/generated";

type Method = "open_item.list";
type Handlers = {
  [M in Method]: (
    params: RpcMethods[M]["params"],
    exchange: {
      answer(result: RpcMethods[M]["result"]): void;
      refuse(error: { code: number; message: string }): void;
    },
  ) => void;
};

export class FakeOpenItems {
  /** In the engine's order. */
  items: OpenItemView[] = [];
  refusal: string | null = null;

  readonly handlers: Handlers = {
    "open_item.list": ({ area, offset = 0, limit = 25 }, { answer, refuse }) => {
      if (this.refusal) return refuse({ code: -32000, message: this.refusal });
      const all = this.items.filter((item) => !area || item.area === area);
      const end = offset + limit;
      answer({
        items: all.slice(offset, end),
        total: all.length,
        next_offset: end < all.length ? end : null,
      });
    },
  };
}
