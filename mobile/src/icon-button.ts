const glyphSize = { toolbar: 20, edit: 15, feedback: 16, secondary: 16 };
export type IconVariant = keyof typeof glyphSize;

export function iconButton(variant: IconVariant, selected = false) {
  return {
    target: { width: 44, height: 44 },
    size: glyphSize[variant],
    tone: variant === "toolbar" || selected ? "ink" : "muted",
  } as const;
}
