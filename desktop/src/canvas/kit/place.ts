// Where a block stands in its Canvas's source. The compiler gives every kit element the line and
// column it was written at (`__at`) and its name (`__block`), added after the type check, and a
// block puts them on its outer element, so a click on it can name that place to Atlas
// (.scratch/files-and-documents/issues/18-click-to-change-a-canvas.md).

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
