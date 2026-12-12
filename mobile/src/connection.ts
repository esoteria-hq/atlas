import { toByteArray } from "base64-js";
import {
  clientHeaders,
  compareVersions,
  DESKTOP_VERSION,
  isDesktopVersion,
} from "../../desktop/src/shared/client-version";
import { isRecord, readJson } from "../../desktop/src/shared/narrow";
import {
  verdictOf,
  PLAN_WORDS,
  type PlanVerdict,
} from "../../desktop/src/shared/sign-in-verdict";
import { serverAddress } from "./server-address";

export const cloud = "https://atlas.esoteria.ai";
export const callback = "ai.esoteria.atlas:/oauth/callback";
export type Credentials = { serverUrl: string; token: string };
export type Profile = Credentials & {
  id: string;
  name: string;
  kind: "cloud" | "paired";
  deviceId: string;
};
export type Invite = { serverUrl: string; ticket: string };

export function readInvite(text: string): Invite {
  const encoded = /^atlas_pair1_([A-Za-z0-9_-]{1,4096})$/.exec(
    text.trim(),
  )?.[1];
  if (encoded) {
    try {
      const bytes = toByteArray(
        encoded.padEnd(Math.ceil(encoded.length / 4) * 4, "="),
      );
      const data = readJson(new TextDecoder().decode(bytes));
      if (
        isRecord(data) &&
        typeof data.server_url === "string" &&
        typeof data.ticket === "string" &&
        /^[a-zA-Z0-9_-]{43}$/.test(data.ticket)
      ) {
        return {
          serverUrl: serverAddress(data.server_url),
          ticket: data.ticket,
        };
      }
    } catch {
      /* Never echo the pasted code. */
    }
  }
  throw new Error("Use a temporary Connect code from Atlas on your computer.");
}

export function cloudCode(url: string, state: string) {
  const result = new URL(url);
  const codes = result.searchParams.getAll("code");
  const states = result.searchParams.getAll("state");
  if (
    !url.startsWith(callback + "?") ||
    result.hash ||
    states.length !== 1 ||
    states[0] !== state ||
    codes.length !== 1 ||
    !codes[0]
  ) {
    throw new Error("Atlas couldn't verify this sign-in. Please start again.");
  }
  return codes[0];
}

export async function connectRequest(
  url: string,
  options: RequestInit,
  api = fetch,
) {
  const abort = new AbortController();
  const timeout = setTimeout(() => abort.abort(), 15000);
  try {
    const response = await api(url, {
      ...options,
      redirect: "error",
      credentials: "omit",
      signal: abort.signal,
    });
    if (response.redirected || (response.url && response.url !== url))
      throw new Error();
    return response;
  } catch {
    throw new Error(
      "Can't reach Atlas. Check the server address and your network.",
    );
  } finally {
    clearTimeout(timeout);
  }
}

export async function exchange({ serverUrl, ticket }: Invite, api = fetch) {
  const response = await connectRequest(
    serverUrl + "/pairing/exchange",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticket, name: "iPhone" }),
    },
    api,
  );
  if (!response.ok)
    throw new Error(
      "Pairing failed. Get a new code from your computer and try again.",
    );
  return credential(response, "paired", serverUrl);
}

export async function redeemCloud(code: string, verifier: string) {
  const response = await connectRequest(cloud + "/desktop/token", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ code, verifier, return: callback }).toString(),
  });
  if (!response.ok) throw new Error("That sign-in expired. Sign in again.");
  return credential(response, "cloud", cloud);
}

async function credential(
  response: Response,
  kind: Profile["kind"],
  serverUrl: string,
) {
  const data: unknown = await response.json().catch(() => null);
  const token = isRecord(data) && data[kind === "cloud" ? "key" : "token"];
  if (
    typeof token !== "string" ||
    !token ||
    !isRecord(data) ||
    typeof data.device_id !== "string" ||
    !data.device_id
  )
    throw new Error("Atlas didn't return a device key.");
  return { kind, serverUrl, token, deviceId: data.device_id };
}

export class Revoked extends Error {}

class PlanRequired extends Error {
  constructor(readonly plan: PlanVerdict) {
    super(PLAN_WORDS[plan].tray);
  }
}

export async function checkConnection(
  credentials: Pick<Profile, "kind" | "serverUrl" | "token">,
  api = fetch,
): Promise<{ plan: PlanVerdict } | { name: string }> {
  try {
    const computer = await verifyServer(credentials, api);
    return { name: credentials.kind === "cloud" ? "Atlas Cloud" : computer };
  } catch (error) {
    if (
      error instanceof PlanRequired &&
      credentials.kind === "cloud" &&
      credentials.serverUrl === cloud
    )
      return { plan: error.plan };
    throw error;
  }
}

export async function verifyServer(credentials: Credentials, api = fetch) {
  return (await inspectServer(credentials, api)).computer;
}

export async function inspectServer(
  { serverUrl, token }: Credentials,
  api = fetch,
) {
  const headers = clientHeaders(token);
  const response = await connectRequest(
    serverUrl + "/health",
    { headers },
    api,
  );
  const verdict = await verdictOf(response);
  if (response.status === 401)
    throw new Revoked("This iPhone no longer has access. Connect again.");
  if (
    verdict === "signed-out" ||
    verdict === "unreachable" ||
    verdict === "not-set-up"
  )
    throw new Error("Can't verify your connection. Try again shortly.");
  if (verdict !== "signed-in") throw new PlanRequired(verdict);
  const data: unknown = await response.json().catch(() => null);
  if (!isRecord(data) || typeof data.version !== "string")
    throw new Error("Check the Atlas server address.");
  const check = await connectRequest(
    serverUrl + "/client/compatibility",
    { headers },
    api,
  );
  const result: unknown = await check.json().catch(() => null);
  if (
    !check.ok ||
    !isRecord(result) ||
    typeof result.min_version !== "string" ||
    !isDesktopVersion(result.min_version)
  )
    throw new Error("Can't check this server's Atlas version.");
  if (compareVersions(DESKTOP_VERSION, result.min_version) < 0)
    throw new Error("Update Atlas on your iPhone to connect.");
  const computer =
    typeof data.computer === "string" && data.computer
      ? data.computer
      : new URL(serverUrl).hostname;
  return { computer, version: data.version, minimum: result.min_version };
}

export async function signOut({ serverUrl, token }: Credentials, api = fetch) {
  const response = await connectRequest(
    serverUrl + "/account/sign-out",
    { method: "POST", headers: clientHeaders(token) },
    api,
  );
  if (response.status === 401) return;
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok || !isRecord(data) || data.signed_out !== 1)
    throw new Error(
      "Atlas couldn't sign out this iPhone. Check the connection and try again.",
    );
}
