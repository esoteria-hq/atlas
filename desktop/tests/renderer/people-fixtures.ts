// The people the Rolodex and person tests share, on Friday Oct 9 2026 at 9:30 am.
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
  profile: {
    lastTouch: at(9, 8),
    openDeal: { amount: 14_400, currency: null },
    tags: ["Renewal"],
  },
};

export const MARTA: Person = {
  id: "p_marta",
  email: "marta@castell.com",
  name: "Marta Ruiz",
  company: "Castell Freight",
  relationship: "client",
  profile: { lastTouch: at(8, 20) },
};

export const LEE: Person = {
  id: "p_lee",
  email: "lee@northwind.io",
  name: "Lee Park",
  company: "Northwind",
  relationship: "prospect",
  profile: { lastTouch: at(9, 8) },
};

export const M_RUIZ: Person = {
  id: "p_mruiz",
  email: "m.ruiz@castell.com",
  name: "M. Ruiz",
  company: "Castell Freight",
  relationship: null,
  profile: { lastTouch: at(9, 1) },
};
