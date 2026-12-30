// The day Home's Today's output tests read.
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

/**
 * An unread document made `minutes` ago: a routine's report, or by `kind` a chat's file or one of
 * Atlas's own.
 */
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
    kind?: "routine" | "document" | "atlas" | "morning" | "pre" | "post";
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

export function holdUp(engine: FakeEngine) {
  atlasWork(
    engine,
    "lost-hubspot",
    {
      title: "HubSpot stopped letting Atlas in",
      needs_you: true,
      stuck: {
        fix: "connect",
        reason: "HubSpot no longer accepts Atlas's sign-in.",
        connector: "hubspot",
      },
    },
    { status: "waiting", wait_reason: "connect" },
  );
}

export const output = () => screen.findByRole("region", { name: "Updates" });
/** Without the `, new` an unseen act's name ends in. */
export const titled = (row: HTMLElement) =>
  (row.getAttribute("aria-label") ?? "").replace(/, new$/, "");

export const rowsOf = (region: HTMLElement) =>
  within(region)
    .getAllByRole("button")
    .filter((button) => button.closest("li") && !/ more today/.test(button.textContent ?? ""));

export async function openResult(
  user: ReturnType<typeof import("@testing-library/user-event").default.setup>,
  text: string,
) {
  const region = await output();
  const row = await within(region).findByRole("button", { name: actOf(text) });
  await pressLeaf(user, row);
  return openedUnder(row);
}

/** Presses a leaf of Home's stacks: one that stands behind is reached by opening its stack. */
export async function pressLeaf(
  user: ReturnType<typeof import("@testing-library/user-event").default.setup>,
  leaf: HTMLElement,
) {
  const behind = leaf.closest<HTMLElement>("[data-behind]")?.dataset.behind ?? "0";
  const shut = leaf.closest(".home-group:not([data-fan])");
  const opener = shut?.querySelector<HTMLElement>("button.home-stack-name");
  if (behind !== "0" && opener) await user.click(opener);
  await user.click(leaf);
}

export function openedUnder(row: HTMLElement): Promise<HTMLElement> {
  return eventually(() => {
    const body = bodyUnder(row);
    if (!body) throw new Error("The row isn't open");
    return body;
  });
}

export const PRIYA_TEXT = "Emailed Priya Shah: Acme pilot, security review notes";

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
