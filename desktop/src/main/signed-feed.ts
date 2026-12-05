// A Linux AppImage's update feed, taken only with Esoteria's signature beside it
// (docs/adr/2026-12-04-linux-updates-are-signed-by-esoterias-release-key.md).
/// <reference types="vite/client" />
import { createPublicKey, KeyObject, verify } from "node:crypto";
import type { OutgoingHttpHeaders } from "node:http";
import type { CancellationToken, CustomPublishOptions } from "builder-util-runtime";
import type { AppUpdater } from "electron-updater";
import { GenericProvider } from "electron-updater/out/providers/GenericProvider";
import type { ProviderRuntimeOptions } from "electron-updater/out/providers/Provider";
import keyFile from "../../build/linux-update-keys.pem?raw";

/** Each PEM public key in a key file's `text`; a key that isn't Ed25519 throws. */
export function updateKeys(text: string): KeyObject[] {
  const blocks = text.match(/-----BEGIN PUBLIC KEY-----[\s\S]+?-----END PUBLIC KEY-----/g) ?? [];
  return blocks.map((block) => {
    const key = createPublicKey(block);
    if (key.asymmetricKeyType !== "ed25519")
      throw new Error("A Linux update key must be an Ed25519 public key.");
    return key;
  });
}

/** The keys this app takes a Linux feed from: desktop/build/linux-update-keys.pem, built in. */
export const RELEASE_KEYS = updateKeys(keyFile);

/** Whether one of `keys` verifies `signature` (base64, as `<feed>.sig` holds it) over the feed's
 * bytes; no signature, or no keys, is never signed. */
export function feedIsSigned(
  feed: string,
  signature: string | null,
  keys: readonly KeyObject[],
): boolean {
  if (signature === null) return false;
  const bytes = Buffer.from(signature.trim(), "base64");
  if (bytes.length !== 64) return false;
  return keys.some((key) => verify(null, Buffer.from(feed, "utf8"), key, bytes));
}

const UNSIGNED =
  "The update feed's signature is missing or doesn't match Atlas's keys, so it was not used.";

function isKeyList(value: unknown): value is readonly KeyObject[] {
  return Array.isArray(value) && value.every((key) => key instanceof KeyObject);
}

/** electron-updater's generic feed, whose text reaches it only once `<feed>.sig` beside it verifies
 * against the keys in the options (`keys`). Made by electron-updater as a custom provider
 * (`setFeedURL`); a feed that doesn't verify throws, which is a failed check. */
export class SignedFeed extends GenericProvider {
  private readonly keys: readonly KeyObject[];

  constructor(
    options: CustomPublishOptions,
    updater: AppUpdater,
    runtimeOptions: ProviderRuntimeOptions,
  ) {
    const url: unknown = options["url"];
    const keys: unknown = options["keys"];
    if (typeof url !== "string") throw new Error("A signed feed needs its URL.");
    if (!isKeyList(keys)) throw new Error("A signed feed needs the keys to check it with.");
    super({ provider: "generic", url }, updater, runtimeOptions);
    this.keys = keys;
  }

  protected override async httpRequest(
    url: URL,
    headers?: OutgoingHttpHeaders | null,
    cancellationToken?: CancellationToken,
  ): Promise<string | null> {
    const feed = await super.httpRequest(url, headers, cancellationToken);
    const beside = new URL(url);
    beside.pathname += ".sig";
    const signature =
      feed === null
        ? null
        : await super.httpRequest(beside, headers, cancellationToken).catch(() => null);
    if (feed === null || !feedIsSigned(feed, signature, this.keys)) throw new Error(UNSIGNED);
    return feed;
  }
}
