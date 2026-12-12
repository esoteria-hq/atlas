import { VENDOR_OF } from "./connector-logos";

const ICON_MODULES = import.meta.glob<string>("../../assets/connector-icons/*.webp", {
  eager: true,
  import: "default",
});

const BRAND_ICONS: Readonly<Record<string, string>> = Object.fromEntries(
  Object.entries(ICON_MODULES).flatMap(([path, url]) => {
    const id = path
      .split("/")
      .at(-1)
      ?.replace(/\.webp$/, "");
    return id ? [[id, url]] : [];
  }),
);

export function iconOf(id: string): string | undefined {
  return BRAND_ICONS[VENDOR_OF[id] ?? id];
}
