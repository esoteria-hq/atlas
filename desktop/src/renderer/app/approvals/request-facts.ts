// What a raw request to Google or Microsoft would do, read out of its body for the card's face: a
// yes is given to what is in sight, never to something folded away. The exact call stays under
// Details.
import type { ApiRequest } from "../../../contract/generated";
import { fieldWords, pointsInside, valueWords } from "../../lib/field-words";

const CAN: Readonly<Record<string, string>> = {
  read: "Can view",
  reader: "Can view",
  view: "Can view",
  viewer: "Can view",
  commenter: "Can comment",
  write: "Can edit",
  writer: "Can edit",
  edit: "Can edit",
  editor: "Can edit",
  owner: "Owns it",
  organizer: "Runs it",
  fileorganizer: "Runs it",
};

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

function parsed(body: string): Record<string, unknown> | null {
  try {
    const read: unknown = JSON.parse(body);
    return isRecord(read) ? read : null;
  } catch {
    return null;
  }
}

/** A file sent as text, which nobody can read. */
const isData = (value: string) => value.length > 400 && !/\s/.test(value);

/** A person or a time written as an object says its one name; null for anything larger. */
function nameOf(value: Record<string, unknown>): string | null {
  if (isRecord(value.emailAddress)) return nameOf(value.emailAddress);
  for (const key of ["email", "address", "emailAddress", "dateTime", "date", "name", "title"]) {
    const said = value[key];
    if (typeof said === "string") return valueWords(said);
  }
  return null;
}

function said(value: unknown): string | null {
  if (typeof value === "string") return value && !isData(value) ? valueWords(value) : null;
  if (typeof value === "number") return value.toLocaleString("en-US");
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (isRecord(value)) return nameOf(value);
  if (!Array.isArray(value)) return null;
  const each = value.map(said).filter((one): one is string => one !== null);
  return each.length && each.length === value.length ? each.join(", ") : null;
}

const SHARES = /invite|share|permission/i;
/** Fields the access lines have said. */
const OF_ACCESS = new Set(["role", "roles", "type", "domain", "emailAddress", "recipients"]);

function access(body: Record<string, unknown>, title: string): [string, string][] {
  const named: unknown[] = Array.isArray(body.roles) ? body.roles : [];
  const roles = [body.role, ...named]
    .filter((role): role is string => typeof role === "string")
    .map((role) => CAN[role.toLowerCase()] ?? fieldWords(role));
  const who =
    body.type === "anyone"
      ? "Anyone with the link"
      : body.type === "domain" && typeof body.domain === "string"
        ? `Everyone at ${body.domain}`
        : (said(body.recipients) ?? said(body.emailAddress));
  return [
    ["Access", roles.length ? roles.join(", ") : "The request doesn't say"],
    ...(who && !title.includes(who) ? [["For", who] satisfies [string, string]] : []),
  ];
}

export function requestFacts(request: ApiRequest, title: string): [string, string][] {
  const body = parsed(request.body);
  const shares = SHARES.test(request.method_id) && request.http_method.toUpperCase() !== "DELETE";
  if (!body) return shares ? access({}, title) : [];
  const facts = Object.entries(body).flatMap(([name, value]): [string, string][] => {
    if (pointsInside(name) || (shares && OF_ACCESS.has(name))) return [];
    const words = said(value);
    return words === null || title.includes(words) ? [] : [[fieldWords(name), words]];
  });
  return shares ? [...access(body, title), ...facts] : facts;
}
