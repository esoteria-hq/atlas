// This computer's passkey for approving purchases, made and used through the helper
// (desktop/native/contract.md: passkey-create, passkey-sign): a Secure Enclave key, each signature
// only after Touch ID names what the engine's challenge pays, read here from the challenge itself.
import { execFile } from "node:child_process";
import { join } from "node:path";
import type {
  PasskeyFailure,
  PasskeyMade,
  PasskeySigned,
  SecurityKeyAccount,
  SecurityKeySelection,
} from "../preload/bridge";
import { isRecord, readJson } from "../shared/narrow";
import { atlasHome } from "./atlas-home";
import { passkeyEdge } from "../preload/edges/passkey";
import { answer } from "./answer";
import { helperEnvironment } from "./helper/unpacking";

/** The helper run once with `args`: its stdout, or null when it refused (usage, exit 2). */
export type RunHelper = (args: string[]) => Promise<string | null>;

export interface PasskeyPlace {
  platform: NodeJS.Platform;
  keyPath: string;
  deviceId: string;
  run: RunHelper;
}

interface PurchaseChallenge {
  shop: string;
  amount: string;
  method: string;
}

const TOUCH_ID_WAIT_MS = 120_000;
const WEBAUTHN_KEY_WAIT_MS = 20_000;

const FAILURES: Record<string, PasskeyFailure> = {
  passkey_cancelled: "cancelled",
  passkey_unavailable: "unavailable",
  no_passkey: "no_passkey",
};

export function passkeyPlace(helper: string, deviceId: string): PasskeyPlace {
  return {
    platform: process.platform,
    keyPath: join(atlasHome(), "passkeys", `${deviceId}.key`),
    deviceId,
    run: (args) =>
      new Promise((resolve) =>
        execFile(
          helper,
          args,
          { timeout: TOUCH_ID_WAIT_MS, windowsHide: true, env: helperEnvironment() },
          (error, stdout) => resolve(error ? null : stdout),
        ),
      ),
  };
}

export async function createPasskey(place: PasskeyPlace): Promise<PasskeyMade> {
  if (place.platform !== "darwin") return { ok: false, why: "unavailable" };
  const reply = await answered(place.run(["passkey-create", place.keyPath]));
  if (!reply.ok) return reply;
  const { public_key: publicKey, algorithm } = reply.fields;
  if (typeof publicKey !== "string" || algorithm !== "es256") return { ok: false, why: "failed" };
  return { ok: true, publicKey, algorithm };
}

/** Signs `challenge` (base64, from `passkey.begin`) once the user confirms it with Touch ID;
 * anything that isn't a purchase challenge for this computer is refused unsigned. */
export async function signChallenge(
  place: PasskeyPlace,
  challenge: unknown,
): Promise<PasskeySigned> {
  if (place.platform !== "darwin") return { ok: false, why: "unavailable" };
  const named = typeof challenge === "string" ? purchaseOf(challenge, place.deviceId) : null;
  if (typeof challenge !== "string" || !named) return { ok: false, why: "failed" };
  const reply = await answered(
    place.run(["passkey-sign", place.keyPath, challenge, promptOf(named)]),
  );
  if (!reply.ok) return reply;
  const { signature } = reply.fields;
  return typeof signature === "string" ? { ok: true, signature } : { ok: false, why: "failed" };
}

/** Touch ID says "Atlas is trying to …" before it. */
function promptOf({ shop, amount, method }: PurchaseChallenge): string {
  const paidWith = method.startsWith("Your ") ? `your ${method.slice(5)}` : method;
  return `approve ${amount} for ${shop}, paid with ${paidWith}`;
}

function purchaseOf(challenge: string, deviceId: string): PurchaseChallenge | null {
  const bytes = Buffer.from(challenge, "base64");
  if (!bytes.length || bytes.toString("base64") !== challenge) return null;
  let said: unknown;
  try {
    said = readJson(bytes.toString("utf8"));
  } catch {
    return null;
  }
  if (!isRecord(said) || said.atlas !== "Approve a purchase" || said.device !== deviceId)
    return null;
  const { shop, amount, method } = said;
  if (typeof shop !== "string" || typeof amount !== "string" || typeof method !== "string")
    return null;
  return { shop, amount, method };
}

type Answered = { ok: true; fields: Record<string, unknown> } | { ok: false; why: PasskeyFailure };

async function answered(running: Promise<string | null>): Promise<Answered> {
  const stdout = await running;
  // A helper without passkeys refuses the command as unknown.
  if (stdout === null) return { ok: false, why: "unavailable" };
  let reply: unknown;
  try {
    reply = readJson(stdout.trim().split("\n").pop() ?? "");
  } catch {
    return { ok: false, why: "failed" };
  }
  if (!isRecord(reply)) return { ok: false, why: "failed" };
  if (reply.ok === true) return { ok: true, fields: reply };
  const error = typeof reply.error === "string" ? reply.error : "";
  return { ok: false, why: FAILURES[error] ?? "failed" };
}

/** Discover/select a WebAuthn security-key credential with a hard bounded wait so sign-in
 * never hangs indefinitely when no hardware key is plugged in. */
export async function selectSecurityKey(
  place: PasskeyPlace,
  rpId: unknown,
  timeoutMs: unknown = WEBAUTHN_KEY_WAIT_MS,
): Promise<SecurityKeySelection> {
  if (place.platform !== "darwin") return { ok: false, status: "unavailable" };
  if (typeof rpId !== "string" || !rpId.trim() || rpId.length > 253) {
    return { ok: false, status: "failed" };
  }
  const waitMs =
    typeof timeoutMs === "number" && Number.isFinite(timeoutMs) && timeoutMs > 0
      ? Math.min(Math.round(timeoutMs), TOUCH_ID_WAIT_MS)
      : WEBAUTHN_KEY_WAIT_MS;
  let timer: ReturnType<typeof setTimeout> | null = null;
  const timed = new Promise<"timeout">((resolve) => {
    timer = setTimeout(() => resolve("timeout"), waitMs);
  });
  const outcome = await Promise.race([
    place.run(["passkey-webauthn-select", rpId.trim(), String(waitMs)]),
    timed,
  ]);
  if (timer) clearTimeout(timer);
  if (outcome === "timeout") return { ok: false, status: "no_key_timeout" };
  if (outcome === null) return { ok: false, status: "unavailable" };
  let reply: unknown;
  try {
    reply = readJson(outcome.trim().split("\n").pop() ?? "");
  } catch {
    return { ok: false, status: "failed" };
  }
  if (!isRecord(reply)) return { ok: false, status: "failed" };
  if (reply.ok === true && typeof reply.credential_id === "string") {
    const rawAccounts = Array.isArray(reply.accounts) ? reply.accounts : [];
    const accounts: SecurityKeyAccount[] = [];
    for (const item of rawAccounts) {
      if (!isRecord(item)) continue;
      const { credential_id, rp_id, user_name, display_name, authenticator_label } = item;
      if (
        typeof credential_id !== "string" ||
        typeof rp_id !== "string" ||
        typeof user_name !== "string"
      )
        continue;
      accounts.push({
        credentialId: credential_id,
        rpId: rp_id,
        userName: user_name,
        ...(typeof display_name === "string" ? { displayName: display_name } : {}),
        ...(typeof authenticator_label === "string"
          ? { authenticatorLabel: authenticator_label }
          : {}),
      });
    }
    return { ok: true, status: "selected", credentialId: reply.credential_id, accounts };
  }
  const error = typeof reply.error === "string" ? reply.error : "";
  if (error === "no_key_timeout") return { ok: false, status: "no_key_timeout" };
  if (error === "passkey_cancelled") return { ok: false, status: "cancelled" };
  if (error === "passkey_unavailable") return { ok: false, status: "unavailable" };
  return { ok: false, status: "failed" };
}

export function answerPasskey(place: () => PasskeyPlace): void {
  answer(passkeyEdge, {
    create: () => createPasskey(place()),
    sign: (_event, challenge: unknown) => signChallenge(place(), challenge),
    selectSecurityKey: (_event, rpId: unknown, timeoutMs?: unknown) =>
      selectSecurityKey(place(), rpId, timeoutMs),
  });
}
