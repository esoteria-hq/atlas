// Light or dark, on Home itself: one key that shows the light it goes to and puts it on, out from
// where it was pressed (lib/wipe.ts). Dark is the dark the user last wore.
import { Icon } from "../../components/icon";
import { wipeFrom } from "../../lib/wipe";
import { useTheme, wear } from "../../store/theme";
import "./theme-key.css";

export function ThemeKey() {
  const dark = useTheme().resolved === "dark";
  return (
    <div className="theme-key">
      <span aria-hidden="true">{dark ? "Light" : "Dark"}</span>
      <button
        type="button"
        data-raw="chip"
        aria-label={dark ? "Light theme" : "Dark theme"}
        onClick={(event) => wipeFrom(event.currentTarget, () => wear(dark ? "light" : "dark"))}
      >
        <Icon name={dark ? "sun" : "moon"} size="m" />
      </button>
    </div>
  );
}
