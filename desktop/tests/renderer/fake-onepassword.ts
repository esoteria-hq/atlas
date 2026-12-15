import { RPC_ERROR_CODES, type RpcMethods } from "../../src/contract/generated";
import type { Handler } from "./fake-approval-cards-engine";

export class FakeOnePassword {
  status = {
    connected: false,
    mode: "disconnected" as const,
    account_label: null as string | null,
    app_version: null as string | null,
    auto_fill: false,
    active_leases: 0,
    detected_on_device: false,
    detected_platform: null as string | null,
    pairing_error: null as string | null,
  };

  readonly requests: RpcMethods["onepassword.list_requests"]["result"]["requests"] = [];

  readonly handlers: {
    [M in Extract<keyof RpcMethods, `onepassword.${string}`>]: Handler<M>;
  } = {
    "onepassword.status": (_params, { answer }) => answer({ ...this.status }),
    "onepassword.connect": (params, { answer }) => {
      this.status = {
        ...this.status,
        connected: true,
        mode: (params.mode ?? "local_desktop_relay") as never,
        account_label: params.account_label ?? this.status.account_label,
        app_version: params.app_version ?? this.status.app_version,
        auto_fill: params.auto_fill ?? this.status.auto_fill,
        pairing_error: null,
      };
      answer({ ...this.status });
    },
    "onepassword.disconnect": (_params, { answer }) => {
      this.status = {
        ...this.status,
        connected: false,
        mode: "disconnected",
        active_leases: 0,
        pairing_error: null,
      };
      answer({ ...this.status });
    },
    "onepassword.set_preference": ({ auto_fill }, { answer }) => {
      this.status = { ...this.status, auto_fill };
      answer({ ...this.status });
    },
    "onepassword.device_detected": ({ detected, platform, app_version }, { answer }) => {
      this.status = {
        ...this.status,
        detected_on_device: detected,
        detected_platform: platform ?? null,
        ...(app_version !== undefined ? { app_version } : {}),
      };
      answer({ ...this.status });
    },
    "onepassword.list_requests": ({ session_id }, { answer }) =>
      answer({
        requests: session_id
          ? this.requests.filter((req) => req.session_id === session_id)
          : [...this.requests],
      }),
    "onepassword.approve_login": ({ request_id }, { answer, refuse }) => {
      const req = this.requests.find((item) => item.id === request_id);
      if (!req)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "No 1Password request found.",
        });
      req.status = "approved";
      answer({ request: req });
    },
    "onepassword.decline_login": ({ request_id }, { answer, refuse }) => {
      const req = this.requests.find((item) => item.id === request_id);
      if (!req)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "No 1Password request found.",
        });
      req.status = "declined";
      answer({ request: req });
    },
    "onepassword.retry_fill": ({ request_id }, { answer, refuse }) => {
      const req = this.requests.find((item) => item.id === request_id);
      if (!req)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "No 1Password request found.",
        });
      req.status = "approved";
      answer({ request: req });
    },
  };
}
