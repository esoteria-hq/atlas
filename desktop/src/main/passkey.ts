// This computer's passkey for approving purchases (.scratch/approvals-auto-review/issues/11), made
// and used through the helper's own process per ask (desktop/native/contract.md: passkey-create,
// passkey-sign): a Secure Enclave key kept at <ATLAS_HOME>/passkeys/<device id>.key, and each
// signature only after Touch ID names what the engine's challenge pays, read here from the
// challenge itself, so the page can neither word the prompt nor have anything else signed.
import { execFile } from "node:child_process";
import { join } from "node:path";
import type { PasskeyFailure, PasskeyMade, PasskeySigned } from "../preload/bridge";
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

/** What the engine's challenge (approvals/spend_approval.py) names, as far as Touch ID says it. */
interface PurchaseChallenge {
  shop: string;
  amount: string;
  method: string;
}

/** A purchase can't wait on a person forever, nor a helper that hangs. */
const TOUCH_ID_WAIT_MS = 120_000;

const FAILURES: Record<string, PasskeyFailure> = {
  passkey_cancelled: "cancelled",
  passkey_unavailable: "unavailable",
  no_passkey: "no_passkey",
};

/** Where this Device's passkey is, and the helper that holds it. */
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
  // Windows Hello isn't built yet (desktop/native/contract.md).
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

/** window.atlas.passkey (preload/edges/passkey.ts), at `place`: the helper and this computer's id,
 * read on every ask. */
export function answerPasskey(place: () => PasskeyPlace): void {
  answer(passkeyEdge, {
    create: () => createPasskey(place()),
    sign: (_event, challenge: unknown) => signChallenge(place(), challenge),
  });
}
