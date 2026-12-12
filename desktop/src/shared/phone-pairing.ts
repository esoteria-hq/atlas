export interface PhoneCode {
  readonly code: string;
  readonly expiresAt: number;
}

/** On a phone, loopback would lead back to the phone itself. Parse first to catch
 * alternate spellings like 127.1 and mapped IPv6 addresses. */
export function phoneAddress(text: string): string | null {
  const value = text.trim();
  if (!/^https:\/\/[^/]/i.test(value) || /[\s"'\\?#]/.test(value)) return null;
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    return null;
  }
  const host = url.hostname.replace(/\.$/, "");
  if (
    !host ||
    url.username ||
    url.password ||
    url.port === "0" ||
    /(^|\.)localhost$/.test(host) ||
    /^(127\.|0\.0\.0\.0$)/.test(host) ||
    /^\[::(1|ffff:(7f[\da-f]{2}:[\da-f]+|0:0))?\]$/.test(host)
  )
    return null;
  const address = url.href.replace(/\/+$/, "");
  return address.length <= 2048 ? address : null;
}

export interface PairedDevice {
  readonly id: string;
  readonly name: string;
  readonly createdAt: string;
}

export type DeviceList =
  | { readonly canManage: false }
  | { readonly canManage: true; readonly devices: readonly PairedDevice[] };
