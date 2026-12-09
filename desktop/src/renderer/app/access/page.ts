// The Signed out and Your plan takeovers, in the main window's first chunk (app/window-pages.ts).
import type { PageFile } from "../window-pages";
import { SignedOut } from "./SignedOut";
import { PlanScreen } from "./PlanScreen";

export const pages = {
  signedOut: { loads: "first-chunk", view: SignedOut },
  plan: { loads: "first-chunk", view: PlanScreen },
} satisfies PageFile;

declare module "../../lib/nav-places" {
  interface Places {
    signedOut: typeof pages.signedOut;
    plan: typeof pages.plan;
  }
}
