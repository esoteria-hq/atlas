// The installed desktop's version and release channel, sent on every engine request and socket.
import { version } from "../../package.json";
import {
  BEARER_SUBPROTOCOL,
  CLIENT_VERSION_HEADER,
  CLIENT_VERSION_SUBPROTOCOL,
} from "../contract/generated";

export const DESKTOP_VERSION = version;
/** A build this many days old must update once a newer one is out, so no
 * computer runs an old Atlas for long after a release. */
export const MAX_BUILD_AGE_DAYS = 14;
export const RELEASE_CHANNELS = ["stable", "canary"] as const;
export type ReleaseChannel = (typeof RELEASE_CHANNELS)[number];

export const isReleaseChannel = (value: unknown): value is ReleaseChannel =>
  value === "stable" || value === "canary";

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

const STABLE_RE = /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/;
const CANARY_RE =
  /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)-canary\.(0|[1-9]\d*)(?:\.(0|[1-9]\d*))?$/;

export const isDesktopVersion = (value: string): boolean =>
  STABLE_RE.test(value) || CANARY_RE.test(value);

interface ParsedVersion {
  core: readonly [bigint, bigint, bigint];
  prerelease: readonly bigint[] | null;
}

function parseVersion(value: string): ParsedVersion {
  const stable = STABLE_RE.exec(value);
  if (stable) {
    return {
      core: [BigInt(stable[1] ?? "0"), BigInt(stable[2] ?? "0"), BigInt(stable[3] ?? "0")],
      prerelease: null,
    };
  }
  const canary = CANARY_RE.exec(value);
  if (canary) {
    const first = BigInt(canary[4] ?? "0");
    const prerelease = canary[5] ? [first, BigInt(canary[5])] : [first];
    return {
      core: [BigInt(canary[1] ?? "0"), BigInt(canary[2] ?? "0"), BigInt(canary[3] ?? "0")],
      prerelease,
    };
  }
  const parts = value.split(".").map((part) => BigInt(part));
  return {
    core: [parts[0] ?? 0n, parts[1] ?? 0n, parts[2] ?? 0n],
    prerelease: null,
  };
}

/** SemVer comparison for stable and canary desktop versions (-1, 0, or 1). */
export function compareVersions(left: string, right: string): -1 | 0 | 1 {
  const a = parseVersion(left);
  const b = parseVersion(right);
  for (let index = 0; index < 3; index++) {
    const diff = (a.core[index] ?? 0n) - (b.core[index] ?? 0n);
    if (diff !== 0n) return diff < 0n ? -1 : 1;
  }
  if (a.prerelease === null && b.prerelease === null) return 0;
  if (a.prerelease === null) return 1;
  if (b.prerelease === null) return -1;
  const count = Math.max(a.prerelease.length, b.prerelease.length);
  for (let index = 0; index < count; index++) {
    const aPart = a.prerelease[index];
    const bPart = b.prerelease[index];
    if (aPart === undefined) return -1;
    if (bPart === undefined) return 1;
    if (aPart !== bPart) return aPart < bPart ? -1 : 1;
  }
  return 0;
}
