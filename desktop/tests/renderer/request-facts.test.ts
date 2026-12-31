// What a raw request to Google or Microsoft shows on its card before the yes.
import { describe, expect, it } from "vitest";
import { requestFacts } from "../../src/renderer/app/approvals/request-facts";

const request = (method_id: string, body: unknown, http_method = "POST") => ({
  app: "Microsoft",
  method_id,
  http_method,
  url: "https://x.example",
  body: body === null ? "" : JSON.stringify(body),
});
const invite = (body: unknown) => requestFacts(request("drive.items.invite", body), "Share a file");

describe("what a share shows", () => {
  it("says what they can do with it, first", () => {
    expect(invite({ recipients: [{ email: "elena@contoso.com" }], roles: ["read"] })).toEqual([
      ["Access", "Can view"],
      ["For", "elena@contoso.com"],
    ]);
    expect(invite({ roles: ["write"], requireSignIn: true })).toEqual([
      ["Access", "Can edit"],
      ["Must sign in", "Yes"],
    ]);
  });

  it("says a link anyone can open is one", () => {
    expect(
      requestFacts(
        request("drive.permissions.create", { role: "reader", type: "anyone" }),
        "Share",
      ),
    ).toEqual([
      ["Access", "Can view"],
      ["For", "Anyone with the link"],
    ]);
  });

  it("never stays silent about access", () => {
    expect(invite({ recipients: [] })[0]).toEqual(["Access", "The request doesn't say"]);
    expect(invite(null)).toEqual([["Access", "The request doesn't say"]]);
  });
});

it("shows every field it can say, but not the title's own words or the app's references", () => {
  expect(
    requestFacts(
      request("tasks.tasks.insert", {
        title: "Call Priya",
        notes: "About the security review",
        due: "2026-10-15",
        listId: "MTIz",
        nested: { deep: { er: 1 } },
      }),
      "Add a task: Call Priya",
    ),
  ).toEqual([
    ["Notes", "About the security review"],
    ["Due", expect.stringContaining("Oct 15")],
  ]);
});
