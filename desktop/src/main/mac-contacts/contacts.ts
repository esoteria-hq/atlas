// The Mac's own Contacts (`mac_contacts`), read through the Helper's Contacts framework commands as
// Grok Bot's FindContacts reads them: people found by name, number or email, each number as the
// card writes it (the engine reads one without its country in the user's region, not the Mac's);
// names for the handles a text names; and whether macOS lets Atlas in, its prompt shown only when
// the user switches Contacts on. Nothing is written.
import type { ContactsFindResult, MacContact, MacContactPhone } from "../../contract/generated";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import type { HelperRequest } from "../helper/client";
import type { HelperReply } from "../helper/protocol";
import { isRecord } from "../../shared/narrow";

export interface ContactsHelper {
  request(request: HelperRequest): Promise<HelperReply>;
}

export const CONTACTS_SETTINGS =
  "x-apple.systempreferences:com.apple.preference.security?Privacy_Contacts";
const NO_PERMISSION =
  "Atlas can't read Contacts on this Mac yet. Allow it in System Settings, Privacy & Security," +
  " Contacts, under Atlas.";

export function macContacts(ports: {
  helper: ContactsHelper;
}): Pick<DeviceHandlers, "contacts.find"> {
  return {
    "contacts.find": async ({ query, limit }) => {
      const reply = await ports.helper.request({ cmd: "contacts-find", query, limit });
      if (!reply.ok) {
        if (reply.error === "contacts_denied")
          throw new DeviceRefused("no_permission", NO_PERMISSION);
        throw new DeviceRefused("failed", "Contacts didn't answer on this Mac.");
      }
      const listed: unknown[] = Array.isArray(reply.contacts) ? reply.contacts : [];
      const contacts = listed.flatMap(contactOf);
      const total = typeof reply.total === "number" ? reply.total : contacts.length;
      return { contacts, total } satisfies ContactsFindResult;
    },
  };
}

/** Whether macOS lets Atlas read Contacts; `asking` shows macOS's prompt first, the first time. */
export async function contactsAccess(
  helper: ContactsHelper,
  asking: boolean,
): Promise<"allowed" | "needs_permission"> {
  const reply = await helper.request({ cmd: "contacts-access", request: asking });
  return reply.ok && reply.access === "granted" ? "allowed" : "needs_permission";
}

/** The Contacts name of each of `handles` the Mac knows; none while macOS keeps Atlas out. */
export async function namesFor(
  helper: ContactsHelper,
  handles: readonly string[],
): Promise<Record<string, string>> {
  if (!handles.length) return {};
  const reply = await helper.request({ cmd: "contacts-resolve", handles: [...handles] });
  if (!reply.ok || !isRecord(reply.names)) return {};
  return Object.fromEntries(
    Object.entries(reply.names).filter(
      (entry): entry is [string, string] => typeof entry[1] === "string",
    ),
  );
}

function contactOf(given: unknown): MacContact[] {
  if (!isRecord(given) || typeof given.name !== "string") return [];
  const phones: unknown[] = Array.isArray(given.phones) ? given.phones : [];
  const emails: unknown[] = Array.isArray(given.emails) ? given.emails : [];
  return [
    {
      name: given.name,
      ...(typeof given.organization === "string" ? { organization: given.organization } : {}),
      phones: phones.flatMap(phoneOf),
      emails: emails.filter((email): email is string => typeof email === "string"),
    },
  ];
}

function phoneOf(given: unknown): MacContactPhone[] {
  if (!isRecord(given) || typeof given.number !== "string") return [];
  return [
    {
      number: given.number,
      ...(typeof given.label === "string" ? { label: given.label } : {}),
    },
  ];
}
