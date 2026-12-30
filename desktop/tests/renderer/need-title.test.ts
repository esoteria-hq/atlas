// What a waiting card is called in every list: the engine's own words for a row, else what the card
// is about, short, and never an address.
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { shortTitle } from "../../src/renderer/api/need-title";

type Body = { kind: string; [field: string]: unknown };

const card = (body: Body, extra: object = {}) =>
  ({
    kind: body.kind,
    row_title: null,
    heading: null,
    summary: "The whole sentence",
    body,
    ...extra,
  }) as never;
const said = (body: Body, extra?: object) => shortTitle(card(body, extra) as ApprovalCard);

describe("a waiting card's short title", () => {
  const event = (attendees: string[], action = "create") => ({
    kind: "calendar.change",
    calendar: { action, title: "Acme security review", attendees },
  });

  it("is a meeting and who it is with", () => {
    expect(said(event(["priya@acme.com"]))).toBe("Acme security review with Priya");
    expect(said(event(["priya.shah@acme.com", "d@x.io"]))).toBe(
      "Acme security review with Priya and 1 more",
    );
    expect(said(event([]))).toBe("Acme security review");
  });

  it("never makes a name of a shared address, and says a change that isn't a new meeting whole", () => {
    expect(said(event(["info@acme.com"]))).toBe("Acme security review");
    expect(said(event(["priya@acme.com"], "delete"))).toBe("The whole sentence");
  });

  it("is an email's subject, and a deal with its new stage", () => {
    expect(said({ kind: "email.send", email: { subject: "Fabrikam pilot: next step" } })).toBe(
      "Fabrikam pilot: next step",
    );
    expect(
      said({
        kind: "crm.change",
        crm: { name: "Acme pilot", stages: ["Contract sent"], changes: [{ new: "Contract sent" }] },
      }),
    ).toBe("Acme pilot to Contract sent");
  });

  it("gives way to the engine's own words for a row", () => {
    expect(said(event(["priya@acme.com"]), { row_title: "Book Priya" })).toBe("Book Priya");
  });
});
