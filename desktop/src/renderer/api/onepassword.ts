// OnePassword (1Password) brokered credential-fill RPCs, event decoders, and local detection sync.
import { type QueryClient, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { RPC_ERROR_CODES } from "../../contract/generated";
import { EngineClient, EngineError } from "../../shared/engine-client";
import { isRecord } from "../../shared/narrow";
import { NO_ONEPASSWORD_DETECTED, type OnePasswordDeviceDetection } from "../../shared/onepassword";
import { useEngine } from "./engine-context";

export type OnePasswordLoginPart = "username" | "password" | "totp";

export interface OnePasswordRequestedLogin {
  site: string;
  origin: string;
  label: string;
  parts: OnePasswordLoginPart[];
}

type OnePasswordLoginStatus =
  "pending" | "approved" | "filling" | "filled" | "declined" | "failed" | "expired" | "ended";

export interface OnePasswordLoginCardView {
  id: string;
  session_id: string;
  task_id: string | null;
  tool_call_id: string;
  goal: string;
  reason: string;
  logins: OnePasswordRequestedLogin[];
  status: OnePasswordLoginStatus;
  expires_at: number;
  error_code: string | null;
  error_message: string | null;
  created_at: number;
  updated_at: number;
}

type OnePasswordConnectMode = "brokered_oauth" | "local_desktop_relay";

export interface OnePasswordStatusView {
  connected: boolean;
  mode: string;
  account_label: string | null;
  app_version: string | null;
  auto_fill: boolean;
  active_leases: number;
  detected_on_device: boolean;
  detected_platform: string | null;
  pairing_error: string | null;
}

interface OnePasswordApprovedCredential {
  origin: string;
  username?: string | null;
  password?: string | null;
  totp?: string | null;
}

interface ConnectOnePasswordParams {
  mode: OnePasswordConnectMode;
  account_label?: string | null;
  app_version?: string | null;
  pairing_token?: string | null;
  auto_fill?: boolean;
}

export const ONEPASSWORD_CARDS_KEY = "onepassword-logins";
const ONEPASSWORD_STATUS_KEY = ["onepassword", "status"] as const;
export const ONEPASSWORD_DEVICE_KEY = ["onepassword", "device"] as const;

export const DISCONNECTED_ONEPASSWORD_STATUS: OnePasswordStatusView = {
  connected: false,
  mode: "disconnected",
  account_label: null,
  app_version: null,
  auto_fill: false,
  active_leases: 0,
  detected_on_device: false,
  detected_platform: null,
  pairing_error: null,
};

const VALID_STATUSES = new Set<string>([
  "pending",
  "approved",
  "filling",
  "filled",
  "declined",
  "failed",
  "expired",
  "ended",
]);

function readString(record: { [key: string]: unknown }, key: string): string | null {
  const value = record[key];
  return typeof value === "string" ? value : null;
}

function readOptionalString(record: { [key: string]: unknown }, key: string): string | null {
  const value = record[key];
  return typeof value === "string" ? value : null;
}

function readBoolean(record: { [key: string]: unknown }, key: string, fallback = false): boolean {
  const value = record[key];
  return typeof value === "boolean" ? value : fallback;
}

function readNumber(record: { [key: string]: unknown }, key: string, fallback = 0): number {
  const value = record[key];
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function isLoginPart(value: unknown): value is OnePasswordLoginPart {
  return value === "username" || value === "password" || value === "totp";
}

function isLoginStatus(value: unknown): value is OnePasswordLoginStatus {
  return typeof value === "string" && VALID_STATUSES.has(value);
}

function parseRequestedLogin(raw: unknown): OnePasswordRequestedLogin | null {
  if (!isRecord(raw)) return null;
  const origin = readString(raw, "origin");
  if (!origin) return null;
  const site = readString(raw, "site") ?? origin;
  const label = readString(raw, "label") ?? site;
  const rawParts = raw.parts;
  const parts = Array.isArray(rawParts) ? rawParts.filter(isLoginPart) : [];
  return { site, origin, label, parts };
}

function parseOnePasswordLoginCard(raw: unknown): OnePasswordLoginCardView | null {
  if (!isRecord(raw)) return null;
  const id = readString(raw, "id");
  const sessionId = readString(raw, "session_id");
  const toolCallId = readString(raw, "tool_call_id");
  const goal = readString(raw, "goal");
  const reason = readString(raw, "reason") ?? "";
  const status = raw.status;
  const expiresAt = raw.expires_at;
  if (
    !id ||
    !sessionId ||
    !toolCallId ||
    goal === null ||
    !isLoginStatus(status) ||
    typeof expiresAt !== "number"
  ) {
    return null;
  }
  const rawLogins = raw.logins;
  const logins = Array.isArray(rawLogins)
    ? rawLogins.map(parseRequestedLogin).filter((item) => item !== null)
    : [];
  return {
    id,
    session_id: sessionId,
    task_id: readOptionalString(raw, "task_id"),
    tool_call_id: toolCallId,
    goal,
    reason,
    logins,
    status,
    expires_at: expiresAt,
    error_code: readOptionalString(raw, "error_code"),
    error_message: readOptionalString(raw, "error_message"),
    created_at: readNumber(raw, "created_at"),
    updated_at: readNumber(raw, "updated_at"),
  };
}

function unwrapCardResult(raw: unknown): OnePasswordLoginCardView | null {
  if (!isRecord(raw)) return null;
  if ("request" in raw) return parseOnePasswordLoginCard(raw.request);
  if ("card" in raw) return parseOnePasswordLoginCard(raw.card);
  return parseOnePasswordLoginCard(raw);
}

/**
 * Extracts a brokered login card from a raw session event frame if it is
 * `onepassword.login_request`.
 */
export function onePasswordCardFromEvent(event: unknown): OnePasswordLoginCardView | null {
  if (!isRecord(event) || event.type !== "onepassword.login_request") return null;
  if ("payload" in event && isRecord(event.payload)) {
    const fromPayload = unwrapCardResult(event.payload);
    if (fromPayload) return fromPayload;
  }
  return unwrapCardResult(event);
}

export function isOnePasswordCardAsking(card: OnePasswordLoginCardView): boolean {
  return card.status === "pending" || card.status === "failed";
}

function parseOnePasswordStatus(raw: unknown): OnePasswordStatusView | null {
  if (!isRecord(raw)) return null;
  const candidate = "status" in raw && isRecord(raw.status) ? raw.status : raw;
  if (typeof candidate.connected !== "boolean") return null;
  return {
    connected: candidate.connected,
    mode:
      readString(candidate, "mode") ?? (candidate.connected ? "brokered_oauth" : "disconnected"),
    account_label: readOptionalString(candidate, "account_label"),
    app_version: readOptionalString(candidate, "app_version"),
    auto_fill: readBoolean(candidate, "auto_fill"),
    active_leases: readNumber(candidate, "active_leases"),
    detected_on_device: readBoolean(candidate, "detected_on_device"),
    detected_platform: readOptionalString(candidate, "detected_platform"),
    pairing_error: readOptionalString(candidate, "pairing_error"),
  };
}

function onePasswordStatusFromEvent(event: unknown): OnePasswordStatusView | null {
  if (!isRecord(event) || event.type !== "onepassword.status") return null;
  if ("payload" in event && isRecord(event.payload)) {
    const fromPayload = parseOnePasswordStatus(event.payload);
    if (fromPayload) return fromPayload;
  }
  return parseOnePasswordStatus(event);
}

function isMethodMissing(error: unknown): boolean {
  return error instanceof EngineError && error.code === RPC_ERROR_CODES.METHOD_NOT_FOUND;
}

async function probeOnePasswordStatus(engine: EngineClient): Promise<OnePasswordStatusView | null> {
  try {
    const raw = await engine.rawRequest("onepassword.status", {});
    return parseOnePasswordStatus(raw) ?? DISCONNECTED_ONEPASSWORD_STATUS;
  } catch (error) {
    if (isMethodMissing(error)) return null;
    throw error;
  }
}

async function fetchOnePasswordStatus(engine: EngineClient): Promise<OnePasswordStatusView> {
  return (await probeOnePasswordStatus(engine)) ?? DISCONNECTED_ONEPASSWORD_STATUS;
}

export async function listOnePasswordRequests(
  engine: EngineClient,
  sessionId?: string | null,
): Promise<OnePasswordLoginCardView[]> {
  try {
    const params: { [key: string]: unknown } =
      sessionId !== undefined && sessionId !== null ? { session_id: sessionId } : {};
    const raw = await engine.rawRequest("onepassword.list_requests", params);
    if (!isRecord(raw) || !Array.isArray(raw.requests)) return [];
    return raw.requests.map(parseOnePasswordLoginCard).filter((card) => card !== null);
  } catch (error) {
    if (isMethodMissing(error)) return [];
    throw error;
  }
}

export async function connectOnePassword(
  engine: EngineClient,
  queries: QueryClient,
  params: ConnectOnePasswordParams,
): Promise<OnePasswordStatusView> {
  const payload: { [key: string]: unknown } = {
    mode: params.mode,
    ...(params.account_label !== undefined ? { account_label: params.account_label } : {}),
    ...(params.app_version !== undefined ? { app_version: params.app_version } : {}),
    ...(params.pairing_token !== undefined ? { pairing_token: params.pairing_token } : {}),
    ...(params.auto_fill !== undefined ? { auto_fill: params.auto_fill } : {}),
  };
  const raw = await engine.rawRequest("onepassword.connect", payload);
  const parsed = parseOnePasswordStatus(raw);
  if (parsed) queries.setQueryData<OnePasswordStatusView>(ONEPASSWORD_STATUS_KEY, parsed);
  else await queries.invalidateQueries({ queryKey: ONEPASSWORD_STATUS_KEY });
  return parsed ?? (await fetchOnePasswordStatus(engine));
}

export async function disconnectOnePassword(
  engine: EngineClient,
  queries: QueryClient,
): Promise<OnePasswordStatusView> {
  const raw = await engine.rawRequest("onepassword.disconnect", {});
  const parsed = parseOnePasswordStatus(raw) ?? DISCONNECTED_ONEPASSWORD_STATUS;
  queries.setQueryData<OnePasswordStatusView>(ONEPASSWORD_STATUS_KEY, parsed);
  return parsed;
}

export async function setOnePasswordAutoFill(
  engine: EngineClient,
  queries: QueryClient,
  autoFill: boolean,
): Promise<OnePasswordStatusView> {
  const raw = await engine.rawRequest("onepassword.set_preference", { auto_fill: autoFill });
  const parsed = parseOnePasswordStatus(raw);
  if (parsed) queries.setQueryData<OnePasswordStatusView>(ONEPASSWORD_STATUS_KEY, parsed);
  else await queries.invalidateQueries({ queryKey: ONEPASSWORD_STATUS_KEY });
  return parsed ?? (await fetchOnePasswordStatus(engine));
}

async function reportOnePasswordDevice(
  engine: EngineClient,
  queries: QueryClient,
  detection: OnePasswordDeviceDetection,
): Promise<OnePasswordStatusView | null> {
  try {
    const raw = await engine.rawRequest("onepassword.device_detected", {
      detected: detection.detected,
      platform: detection.platform,
      ...(detection.app_version !== null ? { app_version: detection.app_version } : {}),
    });
    const parsed = parseOnePasswordStatus(raw);
    if (parsed) queries.setQueryData<OnePasswordStatusView>(ONEPASSWORD_STATUS_KEY, parsed);
    return parsed;
  } catch (error) {
    if (isMethodMissing(error)) return null;
    throw error;
  }
}

export async function approveOnePasswordLogin(
  engine: EngineClient,
  requestId: string,
  credentials: OnePasswordApprovedCredential[],
): Promise<OnePasswordLoginCardView | null> {
  const raw = await engine.rawRequest("onepassword.approve_login", {
    request_id: requestId,
    credentials,
  });
  return unwrapCardResult(raw);
}

export async function declineOnePasswordLogin(
  engine: EngineClient,
  requestId: string,
  fallbackToForm: boolean,
): Promise<OnePasswordLoginCardView | null> {
  const raw = await engine.rawRequest("onepassword.decline_login", {
    request_id: requestId,
    fallback_to_form: fallbackToForm,
  });
  return unwrapCardResult(raw);
}

export async function retryOnePasswordFill(
  engine: EngineClient,
  requestId: string,
): Promise<OnePasswordLoginCardView | null> {
  const raw = await engine.rawRequest("onepassword.retry_fill", {
    request_id: requestId,
  });
  return unwrapCardResult(raw);
}

async function detectLocalOnePassword(): Promise<OnePasswordDeviceDetection> {
  const bridge = window.atlas.onepassword;
  if (!bridge) return NO_ONEPASSWORD_DETECTED;
  try {
    return await bridge.detect();
  } catch {
    return NO_ONEPASSWORD_DETECTED;
  }
}

export function useOnePasswordStatus() {
  const engine = useEngine();
  const queries = useQueryClient();
  useEffect(
    () =>
      engine.onAnyProfileEvent((event) => {
        const status = onePasswordStatusFromEvent(event);
        if (status) {
          queries.setQueryData<OnePasswordStatusView>(ONEPASSWORD_STATUS_KEY, status);
          return;
        }
        const raw: unknown = event;
        if (isRecord(raw) && raw.type === "onepassword.status") {
          void queries.invalidateQueries({ queryKey: ONEPASSWORD_STATUS_KEY });
        }
      }),
    [engine, queries],
  );
  return useQuery({
    queryKey: ONEPASSWORD_STATUS_KEY,
    queryFn: () => probeOnePasswordStatus(engine),
  });
}

export function useLocalOnePasswordDetection() {
  return useQuery({
    queryKey: ONEPASSWORD_DEVICE_KEY,
    queryFn: detectLocalOnePassword,
  });
}

/** Syncs local 1Password app detection to the engine on mount and window focus. */
export function useOnePasswordDeviceSync(engine: EngineClient, queries: QueryClient): void {
  useEffect(() => {
    let active = true;
    const sync = async () => {
      const detection = await detectLocalOnePassword();
      if (!active) return;
      queries.setQueryData<OnePasswordDeviceDetection>(ONEPASSWORD_DEVICE_KEY, detection);
      await reportOnePasswordDevice(engine, queries, detection).catch(() => undefined);
    };
    void sync();
    const onFocus = () => {
      void sync();
    };
    window.addEventListener("focus", onFocus);
    const unsubProfile = engine.onAnyProfileEvent((event) => {
      const status = onePasswordStatusFromEvent(event);
      if (status) queries.setQueryData<OnePasswordStatusView>(ONEPASSWORD_STATUS_KEY, status);
    });
    return () => {
      active = false;
      window.removeEventListener("focus", onFocus);
      unsubProfile();
    };
  }, [engine, queries]);
}
