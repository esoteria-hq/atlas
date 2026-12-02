// The installed desktop's stable version, sent on every engine request and socket.
import { version } from "../../package.json";
import {
  BEARER_SUBPROTOCOL,
  CLIENT_VERSION_HEADER,
  CLIENT_VERSION_SUBPROTOCOL,
} from "../contract/generated";

export const DESKTOP_VERSION = version;
/** A build this many days old must update once a newer one is out, as Grok Bot's does, so no
 * computer runs an old Atlas for long after a release. */
export const MAX_BUILD_AGE_DAYS = 14;
/** A socket's subprotocols: the key, then this version; the website's has no key, which rides its
 * cookie instead. */
export const clientProtocols = (token: string): string[] => [
  ...(token ? [BEARER_SUBPROTOCOL + token] : []),
  CLIENT_VERSION_SUBPROTOCOL + DESKTOP_VERSION,
];

export const clientHeaders = (token: string): Record<string, string> => ({
  Authorization: `Bearer ${token}`,
  [CLIENT_VERSION_HEADER]: DESKTOP_VERSION,
});
export const isDesktopVersion = (value: string): boolean =>
  /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/.test(value);
