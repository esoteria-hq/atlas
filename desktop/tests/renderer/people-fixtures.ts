// The people the Rolodex and person tests share, on Friday Oct 9 2026 at 9:30 am: Dana, a client
// the rep owes a step; Marta, a client gone quiet; M. Ruiz, who looks like Marta; and Lee, a
// prospect.
import type { Person } from "../../src/renderer/api/people";

export const NOW = new Date(2026, 9, 9, 9, 30);

/** 10 am on a day of 2026 (`month` from 0). */
export const at = (month: number, day: number) => new Date(2026, month, day, 10, 0).toISOString();

export const DANA: Person = {
  id: "p_dana",
  email: "dana@keelmarine.com",
  name: "Dana Kim",
  title: "Head of Operations",
  company: "Keel Marine",
  companyDomain: "keelmarine.com",
  relationship: "client",
  evidence: [
    { kind: "invoice", from: "mail" },
    { kind: "invoice", from: "mail" },
  ],
  lastTouch: at(9, 8),
  twoWay: true,
  openAmount: 14_400,
  nextStep: "Send the renewal terms",
  nextStepDue: "2026-10-09",
  nextStepWhose: "user",
  tags: ["Renewal"],
};

export const MARTA: Person = {
  id: "p_marta",
  email: "marta@castell.com",
  name: "Marta Ruiz",
  company: "Castell Freight",
  relationship: "client",
  evidence: [{ kind: "contract", from: "file" }],
  lastTouch: at(8, 20),
  twoWay: true,
};

export const LEE: Person = {
  id: "p_lee",
  email: "lee@northwind.io",
  name: "Lee Park",
  company: "Northwind",
  relationship: "prospect",
  evidence: [{ kind: "thread", from: "mail" }],
  lastTouch: at(9, 8),
  twoWay: true,
};

export const M_RUIZ: Person = {
  id: "p_mruiz",
  email: "m.ruiz@castell.com",
  name: "M. Ruiz",
  company: "Castell Freight",
  relationship: null,
  met: true,
  lastTouch: at(9, 1),
};
