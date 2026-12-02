// The day Home's Today's output tests read: a rule's sends, a deal's worth, a saved figure, and
// the records, reports and holding-up card they seed; a Did row opened in place.
import { eventually } from "./eventually";
import { screen, within } from "@testing-library/react";
import type { FinancialView, TrailRecord as WireRecord, Worth } from "../../src/contract/generated";
import { atlasWork, publishedFile } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { wireRecord } from "./fake-trail-engine";
import { openedUnder as bodyUnder, actOf } from "./open-main-window";
import { dayKeyOf } from "../../src/renderer/lib/time";

export const RULE = "Send Acme follow-ups without asking";
export const minutesAgo = (minutes: number) => Date.now() / 1000 - minutes * 60;

export const DEAL: Worth = {
  deal_id: "deal-1",
  amount_cents: 4_800_000,
  currency: "USD",
  book: "grow",
  basis: "Acme pilot",
  how: "Acme's open deal, $48,000 at Proposal, read from HubSpot",
  source: "HubSpot deal 1",
  by: "atlas",
};

/** A Result's money research, finished: it keeps $1,200 a year. */
export const SAVED: FinancialView = {
  status: "assessed",
  revision: 1,
  assessed_revision: 1,
  eligible: true,
  category: "save",
  amount_cents: 120_000,
  currency: "USD",
  cadence: null,
  outcome_id: "benefit-acme",
  assessment: null,
  error: null,
};

/** Work that went with no card, unseen: one of Today's output's Results. */
export function did(record: Pick<WireRecord, "id" | "text" | "by" | "at"> & Partial<WireRecord>) {
  return wireRecord({
    kind: "did",
    origin: "email_draft",
    out: true,
    seen: false,
    went_without_card: true,
    ...record,
  });
}

/** An unread document made `minutes` ago: a routine's report titled as the engine titles it, or
 * (`kind` document) a file from the chat named `routine`, or (`kind` atlas) one of Atlas's own
 * work's. */
export function report(
  engine: FakeEngine,
  name: string,
  routine: string,
  minutes: number,
  {
    kind = "routine",
    preview = "",
    read = false,
    page = false,
  }: {
    kind?: "routine" | "document" | "atlas" | "morning";
    preview?: string;
    read?: boolean;
    page?: boolean;
  } = {},
) {
  const file = publishedFile(engine, `${routine}-run`, name);
  engine.documents.set(file.id, {
    id: file.id,
    kind,
    title: name.replace(/\.[a-z]+$/, ""),
    file_name: name,
    page,
    preview,
    for_date: dayKeyOf(new Date()),
    created_at: minutesAgo(minutes),
    task_id: `${routine}-run`,
    body: "",
    made_in: routine,
    read_at: read ? minutesAgo(minutes) : null,
    file_id: file.id,
    routine_id: kind === "routine" ? routine : null,
  });
}

/** Atlas's work stuck on the user: a Now need, so Home shows its holding-up card. */
export function holdUp(engine: FakeEngine) {
  atlasWork(
    engine,
    "lost-hubspot",
    {
      title: "HubSpot stopped letting Atlas in",
      needs_you: true,
      stuck_reason: "HubSpot no longer accepts Atlas's sign-in.",
      stuck_fix: "connect",
      stuck_connector: "hubspot",
    },
    { status: "waiting", wait_reason: "connect" },
  );
}

export const output = () => screen.findByRole("region", { name: "Today" });
/** A row's name as printed, without the `, new` an unseen act's name ends in (R143). */
export const titled = (row: HTMLElement) =>
  (row.getAttribute("aria-label") ?? "").replace(/, new$/, "");

export const rowsOf = (region: HTMLElement) =>
  within(region)
    .getAllByRole("button")
    .filter((button) => button.closest("li") && !/ more today/.test(button.textContent ?? ""));

/** The Did row named `text` in Today's output, opened: the Result in place, under its row. */
export async function openResult(
  user: ReturnType<typeof import("@testing-library/user-event").default.setup>,
  text: string,
) {
  const region = await output();
  const row = await within(region).findByRole("button", { name: actOf(text) });
  await user.click(row);
  return openedUnder(row);
}

/** What an opened row shows under it, in place: the row grows, it holds no card of its own. */
export function openedUnder(row: HTMLElement): Promise<HTMLElement> {
  return eventually(() => {
    const body = bodyUnder(row);
    if (!body) throw new Error("The row isn't open");
    return body;
  });
}

export const PRIYA_TEXT = "Emailed Priya Shah: Acme pilot, security review notes";

/** An email a rule let go, made when the test's clock says. */
export const priya = () =>
  did({
    id: "card:priya",
    text: PRIYA_TEXT,
    at: minutesAgo(6),
    by: { kind: "rule", name: RULE },
    value: DEAL,
    sent: {
      to: ["Priya Shah <priya@acme.com>"],
      subject: "Acme pilot: security review notes",
      body: "Hi Priya, here are the notes from Tuesday's security review.",
    },
    opens: { url: "https://mail.google.com/mail/u/0/#sent/abc", app: "Gmail" },
  });
