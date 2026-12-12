export type IconVariant = "toolbar" | "edit" | "feedback" | "secondary";

export function iconButton(variant: IconVariant, selected = false) {
  return {
    target: { width: 44, height: 44 },
    size: 21,
    tone: "ink" as const,
  };
}
