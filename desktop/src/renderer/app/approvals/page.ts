// Needs you in the main window, in its first chunk (app/window-pages.ts).
import type { PageFile } from "../window-pages";
import { ApprovalsPage } from "./ApprovalsPage";

export const pages = {
  approvals: { loads: "first-chunk", view: ApprovalsPage },
} satisfies PageFile;

declare module "../../lib/nav-places" {
  interface Places {
    approvals: typeof pages.approvals;
  }
}
