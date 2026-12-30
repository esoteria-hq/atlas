// The app a card acts in, by its own one-colour logo: what an approval card's plate and its row on
// Needs you wear in place of a drawn icon. An app with no logo here keeps its kind's icon.
import type { CSSProperties } from "react";
import type { ApprovalCard } from "../../../contract/generated";
import { Icon } from "../../components/icon";
import type { Light } from "../../lib/lights";
import { cn } from "../../lib/utils";
import "../../components/card-ink.css";
import { iconOf, logoOf } from "../connectors";
import { ICON } from "./card-icons";
import { appOf } from "./lost-app";

/** The app's name as its logo is filed: "HubSpot" is `hubspot`. */
const filedAs = (app: string): string => app.toLowerCase().replace(/[^a-z0-9]+/g, "");

function appNamed(card: ApprovalCard): string | undefined {
  const { body } = card;
  if (body.kind === "slack.send") return "slack";
  if (body.kind === "google.request") return "google";
  if (body.kind === "microsoft.request") return "microsoft";
  if (body.kind === "browser.send") return body.browser.site;
  if (body.kind === "instantly.send") return "instantly";
  if (body.kind === "tool.request") return body.request.app;
  return appOf(card);
}

/** The logo filed under an app's name or id, when Atlas holds one. */
export function logoFiled(app: string | null | undefined): string | null {
  const id = app ? filedAs(app) : "";
  return id && (logoOf(id) || iconOf(id)) ? id : null;
}

/** The logo's id, when Atlas holds one. */
export function logoIdOf(card: ApprovalCard): string | null {
  return logoFiled(appNamed(card));
}

export function AppLogo({ id, className }: { id: string; className?: string }) {
  const logo = logoOf(id);
  if (logo)
    return (
      <svg
        viewBox="0 0 24 24"
        fill="currentColor"
        aria-hidden="true"
        data-app-logo={id}
        className={cn("flex-none", className)}
      >
        <path d={logo.d} />
      </svg>
    );
  const icon = iconOf(id);
  if (!icon) return null;
  const drawn: CSSProperties & Record<`--${string}`, string> = { "--logo": `url("${icon}")` };
  return (
    <span
      aria-hidden="true"
      data-app-logo={id}
      className={cn("card-logo flex-none", className)}
      style={drawn}
    />
  );
}

/** The app's logo on the plate its card wears it on, in any list or search. */
export function AppPlate({
  id,
  light,
  deep = false,
  small = false,
}: {
  id: string;
  light: Light;
  /** It waits on the user. */
  deep?: boolean;
  small?: boolean;
}) {
  return (
    <span
      aria-hidden="true"
      data-plate={deep ? "deep" : "light"}
      data-light={light}
      className={cn(
        "plate grid flex-none place-items-center rounded-[10px]",
        small ? "size-8" : "size-10",
      )}
    >
      <AppLogo id={id} className={small ? "size-[18px]" : "size-5"} />
    </span>
  );
}

/** The app's logo where a row's bare icon stands. */
export const AppRowLogo = ({ id }: { id: string }) => (
  <span aria-hidden="true" className="grid h-8 w-[18px] flex-none place-items-center text-ink-2">
    <AppLogo id={id} className="size-[18px]" />
  </span>
);

/** What a row about `card` leads with: the app's logo, else its kind's icon, with no tile. */
export function CardRowMark({ card }: { card: ApprovalCard }) {
  const id = logoIdOf(card);
  return (
    <span aria-hidden="true" className="grid size-8 flex-none place-items-center text-ink-2">
      {id ? <AppLogo id={id} className="size-4" /> : <Icon name={ICON[card.kind]} />}
    </span>
  );
}
