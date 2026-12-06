// Where a block stands in its Canvas's source (`__at`, `__block`), so a click can name it to Atlas.

export interface Placed {
  "data-canvas-at"?: string;
  "data-canvas-block"?: string;
}

export function placed(props: object): Placed {
  const at: unknown = Reflect.get(props, "__at");
  const block: unknown = Reflect.get(props, "__block");
  if (typeof at !== "string") return {};
  return typeof block === "string"
    ? { "data-canvas-at": at, "data-canvas-block": block }
    : { "data-canvas-at": at };
}
