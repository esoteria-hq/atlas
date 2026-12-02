// The Mac's own Contacts through the Helper: people found by name, number or email, each number as
// the card writes it (the engine reads it in the user's region); names for the handles texts name;
// refused, and asked for at switch-on only, while macOS keeps Atlas out.
import { describe, expect, it } from "vitest";
import { DeviceRefused } from "../../src/main/device/asks";
import type { HelperRequest } from "../../src/main/helper/client";
import type { HelperReply } from "../../src/main/helper/protocol";
import { contactsAccess, macContacts, namesFor } from "../../src/main/mac-contacts/contacts";

/** A Helper answering each command as `replies` says, and keeping what it was asked. */
function helper(replies: Record<string, HelperReply>) {
  const asked: HelperRequest[] = [];
  return {
    asked,
    request: async (request: HelperRequest): Promise<HelperReply> => {
      asked.push(request);
      return replies[request.cmd] ?? { ok: false, error: "unknown_command" };
    },
  };
}

const PRIYA = {
  name: "Priya Shah",
  organization: "Acme",
  phones: [
    { number: "(555) 123-4567", label: "mobile" },
    { number: "+44 7700 900123", label: "work" },
    { number: "123", label: "other" },
  ],
  emails: ["priya@acme.com"],
};

describe("the Mac's Contacts", () => {
  it("finds people, each number as the card writes it", async () => {
    const book = helper({ "contacts-find": { ok: true, contacts: [PRIYA], total: 3 } });

    const found = await macContacts({ helper: book })["contacts.find"]({
      query: "priya",
      limit: 1,
    });

    expect(book.asked).toEqual([{ cmd: "contacts-find", query: "priya", limit: 1 }]);
    expect(found).toEqual({
      contacts: [
        {
          name: "Priya Shah",
          organization: "Acme",
          phones: [
            { number: "(555) 123-4567", label: "mobile" },
            { number: "+44 7700 900123", label: "work" },
            { number: "123", label: "other" },
          ],
          emails: ["priya@acme.com"],
        },
      ],
      total: 3,
    });
  });

  it("is refused while macOS keeps Atlas out of Contacts", async () => {
    const book = helper({ "contacts-find": { ok: false, error: "contacts_denied" } });

    await expect(
      macContacts({ helper: book })["contacts.find"]({ query: "x", limit: 5 }),
    ).rejects.toBeInstanceOf(DeviceRefused);
  });

  it("asks macOS only when asked to, and reads whether it let Atlas in", async () => {
    const granted = helper({ "contacts-access": { ok: true, access: "granted" } });
    const notAsked = helper({ "contacts-access": { ok: true, access: "not_asked" } });

    expect(await contactsAccess(granted, false)).toBe("allowed");
    expect(await contactsAccess(notAsked, true)).toBe("needs_permission");
    expect(granted.asked).toEqual([{ cmd: "contacts-access", request: false }]);
    expect(notAsked.asked).toEqual([{ cmd: "contacts-access", request: true }]);
  });

  it("names the handles it knows, and none while macOS keeps Atlas out", async () => {
    const known = helper({ "contacts-resolve": { ok: true, names: { "+15551234567": "Priya" } } });
    const denied = helper({ "contacts-resolve": { ok: false, error: "contacts_denied" } });

    expect(await namesFor(known, ["+15551234567", "sam@acme.com"])).toEqual({
      "+15551234567": "Priya",
    });
    expect(await namesFor(denied, ["+15551234567"])).toEqual({});
    expect(await namesFor(known, [])).toEqual({});
  });
});
