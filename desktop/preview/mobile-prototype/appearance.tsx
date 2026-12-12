import { createContext, useContext, useSyncExternalStore } from "react";
import nightLogo from "../../src/renderer/assets/brand/lockup-small-dark.svg";
import logo from "../../src/renderer/assets/brand/lockup-small-light.svg";

export const themes = ["System", "Light", "Dark", "Obsidian"] as const;
export type Theme = (typeof themes)[number];
const media = matchMedia("(prefers-color-scheme: dark)");
function subscribe(callback: () => void) {
  media.addEventListener("change", callback);
  return () => media.removeEventListener("change", callback);
}
export function usePalette(theme: Theme) {
  const dark = useSyncExternalStore(subscribe, () => media.matches);
  return theme === "System" ? (dark ? "Dark" : "Light") : theme;
}
export const Appearance = createContext<{
  theme: Theme;
  palette: Theme;
  select: (t: Theme) => void;
} | null>(null);
export function useAppearance() {
  const value = useContext(Appearance);
  if (!value) throw new Error("Missing appearance");
  return value;
}
export function AppearancePicker() {
  const { theme, select } = useAppearance();
  return (
    <div className="tabs appearance">
      {themes.map((t) => (
        <button key={t} aria-pressed={theme === t} onClick={() => select(t)}>
          <span className={theme === t ? "dark" : ""}>{t}</span>
        </button>
      ))}
    </div>
  );
}
export function Lockup() {
  const { palette } = useAppearance();
  return <img src={palette === "Light" ? logo : nightLogo} width="116" alt="Atlas" />;
}
