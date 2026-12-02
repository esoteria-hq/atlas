// The work areas' pages in the main window, loaded when first wanted (app/window-pages.ts): one
// view, `WorkPage`, given each area's id (FIX-SPEC-R6 S2), and the More page of every drawn area.
// Marketing and Operations are pages here and are reachable from no door until their `rail` is
// true (R158): the rail, ⌘K, the phrases and the links read the drawn areas only.
import type { PageFile } from "../window-pages";

export const pages = {
  sales: {
    loads: "lazy",
    view: () => import("./WorkPage").then((page) => page.SalesPage),
  },
  marketing: {
    loads: "lazy",
    view: () => import("./WorkPage").then((page) => page.MarketingPage),
  },
  finance: {
    loads: "lazy",
    view: () => import("./WorkPage").then((page) => page.FinancePage),
  },
  operations: {
    loads: "lazy",
    view: () => import("./WorkPage").then((page) => page.OperationsPage),
  },
  work: {
    loads: "lazy",
    view: () => import("./MorePage").then((page) => page.MorePage),
  },
} satisfies PageFile;

declare module "../shell/nav" {
  interface Places {
    sales: typeof pages.sales;
    marketing: typeof pages.marketing;
    finance: typeof pages.finance;
    operations: typeof pages.operations;
    work: typeof pages.work;
  }
}
