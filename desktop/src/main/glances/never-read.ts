// What a Glance never reads: Compose's password and sign-in list (`CAPTURE_BLOCKLIST`), plus banks,
// payroll and health pages, matched as the helper matches `blocked` (native/contract.md,
// `capture`).
import { CAPTURE_BLOCKLIST } from "../../contract/generated";

/** Banks, cards and money apps the user signs in to, the largest in the US, UK and India. */
const BANKS = [
  "chase.com",
  "bankofamerica.com",
  "wellsfargo.com",
  "citi.com",
  "capitalone.com",
  "usbank.com",
  "pnc.com",
  "americanexpress.com",
  "discover.com",
  "ally.com",
  "schwab.com",
  "fidelity.com",
  "vanguard.com",
  "hsbc.com",
  "hsbc.co.uk",
  "barclays.co.uk",
  "lloydsbank.com",
  "natwest.com",
  "santander.co.uk",
  "monzo.com",
  "revolut.com",
  "wise.com",
  "paypal.com",
  "venmo.com",
  "mercury.com",
  "brex.com",
  "onlinesbi.sbi",
  "hdfcbank.com",
  "icicibank.com",
  "axisbank.com",
];

/** Payroll and pay slips. */
const PAYROLL = [
  "adp.com",
  "gusto.com",
  "paychex.com",
  "rippling.com",
  "deel.com",
  "justworks.com",
  "paylocity.com",
  "paycom.com",
  "trinet.com",
  "myworkday.com",
];

/** Patient portals and health records. */
const HEALTH = [
  "mychart.com",
  "mychart.org",
  "zocdoc.com",
  "onemedical.com",
  "kp.org",
  "healthcare.gov",
  "nhsapp.service.nhs.uk",
];

export interface GlanceBlocklist {
  apps: string[];
  hosts: string[];
}

/** The `blocked` every `window-text` carries. */
export const GLANCE_NEVER_READ: GlanceBlocklist = {
  apps: [...CAPTURE_BLOCKLIST.apps],
  hosts: [...CAPTURE_BLOCKLIST.hosts, ...BANKS, ...PAYROLL, ...HEALTH],
};

/** Combine the built-in never-read list with the user's own blocked apps and hosts. */
export function mergedNeverRead(extra?: Partial<GlanceBlocklist>): GlanceBlocklist {
  if (!extra || (!extra.apps?.length && !extra.hosts?.length)) return GLANCE_NEVER_READ;
  const apps = [
    ...new Set([...GLANCE_NEVER_READ.apps, ...(extra.apps ?? []).map((a) => a.toLowerCase())]),
  ];
  const hosts = [
    ...new Set([...GLANCE_NEVER_READ.hosts, ...(extra.hosts ?? []).map((h) => h.toLowerCase())]),
  ];
  return { apps, hosts };
}

/** Whether a read of this window is one a Glance never keeps, checked again on what the helper
 * answered so nothing on the list leaves the Mac even from a helper that didn't check. */
export function isNeverRead(
  read: { app: string; bundleId?: string; url?: string },
  extra?: Partial<GlanceBlocklist>,
): boolean {
  const list = mergedNeverRead(extra);
  const app = read.app.toLowerCase();
  const bundleId = read.bundleId?.toLowerCase();
  if (list.apps.some((entry) => app.startsWith(entry) || bundleId === entry)) return true;
  const host = hostOf(read.url);
  return host !== null && list.hosts.some((entry) => host === entry || host.endsWith(`.${entry}`));
}

/** A page address's host, lowercase and without a final dot; null for none or one that isn't a URL. */
export function hostOf(url: string | undefined): string | null {
  if (!url) return null;
  try {
    return new URL(url).hostname.toLowerCase().replace(/\.+$/, "");
  } catch {
    return null;
  }
}
