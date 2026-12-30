// The ink a kind of app is marked in: its own icon's (components/icon-light.ts).
import { lightOfIcon } from "../../components/icon-light";
import type { Light } from "../../lib/lights";
import { CATEGORIES, type Category } from "./connector-categories";

export function categoryLight(category: Category): Light {
  const icon = CATEGORIES.find((one) => one.id === category)?.icon;
  return (icon && lightOfIcon(icon)) ?? "lake";
}
