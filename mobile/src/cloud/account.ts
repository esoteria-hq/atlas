import { cloud, connectRequest, type Profile } from "../connection";
import { clientHeaders } from "../../../desktop/src/shared/client-version";
import {
  isAccountView,
  isAccountSignOutResult,
  isBillingView,
  type BillingRenewing,
  isPlanView,
  type BillingCancelReason,
} from "../../../desktop/src/contract/generated";
import {
  shaped,
  isFlag,
  isNumber,
  orNull,
  isText,
  listOf,
} from "../../../desktop/src/contract/guards";
import {
  answerOf,
  contractAnswer,
  inviteOf,
  refusalOf,
} from "../../../desktop/src/shared/gateway-answer";
import {
  isStripePortal,
  COULDNT_OPEN_STRIPE,
} from "../../../desktop/src/shared/stripe-portal";

const isBillingRenewing = shaped<BillingRenewing>({
  renews: isFlag,
  until: orNull(isNumber),
});
const isPairing = shaped({
  devices: listOf(
    shaped({ id: isText, name: isText, current: isFlag, created_at: isText }),
  ),
  can_manage: isFlag,
});

export function invoiceLink(url: string | null) {
  return url?.startsWith("https://invoice.stripe.com/") ? url : null;
}

export type Device = {
  id: string;
  label: string;
  here: boolean;
  website: boolean;
  since: number | null;
  seen?: number;
};
type Devices = { devices: Device[]; email?: string | null; shared?: boolean };

export function account(profile: Profile, api = fetch) {
  const { kind, serverUrl, token, deviceId } = profile;
  const headers = clientHeaders(token);
  async function gateway(path: string, body?: object, optional = false) {
    if (kind !== "cloud" || serverUrl !== cloud)
      throw new Error("This action requires an Atlas Cloud account.");
    const response = await connectRequest(
      cloud + "/account" + path,
      body
        ? {
            method: "POST",
            headers: { ...headers, "Content-Type": "application/json" },
            body: JSON.stringify(body),
          }
        : { headers },
      api,
    );
    if (!response.ok && !(optional && response.status === 404)) {
      if (response.status === 401)
        throw new Error("Sign in to Atlas Cloud again.");
      throw new Error(
        refusalOf(await answerOf(response)) ??
          "Atlas couldn’t reach your account. Try again.",
      );
    }
    return response;
  }
  return {
    async devices(): Promise<Devices> {
      if (kind === "paired") {
        const response = await connectRequest(
          serverUrl + "/pairing/devices",
          { headers },
          api,
        );
        if (!response.ok)
          throw new Error("Atlas couldn’t list the devices on this server.");
        const { devices } = await contractAnswer(response, isPairing);
        return {
          devices: devices.map((d) => ({
            id: d.id,
            label: d.name,
            here: d.current || d.id === deviceId,
            website: false,
            since: Date.parse(d.created_at) / 1000 || null,
          })),
        };
      }
      const result = await contractAnswer(await gateway(""), isAccountView);
      return {
        email: result.email,
        shared: result.shared_key,
        devices: result.devices.map((d) => ({
          id: d.id,
          label: d.label,
          here: d.here || d.id === deviceId,
          website: d.kind === "website",
          since: d.signed_in_at,
          seen: d.last_seen,
        })),
      };
    },
    async signOut(id: string) {
      if (
        id === deviceId ||
        (id !== "others" && !/^dev_[a-f0-9]{16}$/.test(id))
      )
        throw new Error("Choose another device.");
      const path =
        id === "others" ? "/sign-out-others" : "/devices/" + id + "/sign-out";
      return (
        await contractAnswer(await gateway(path, {}), isAccountSignOutResult)
      ).signed_out;
    },
    async invite() {
      const result = await inviteOf(await gateway("/invite", undefined, true));
      if (
        result &&
        (!result.link.startsWith(cloud + "/invite/") ||
          !/^[A-Za-z0-9_-]{6,32}$/.test(
            result.link.slice((cloud + "/invite/").length),
          ))
      )
        throw new Error("Atlas couldn’t verify your invite link.");
      return result;
    },
    async email() {
      await gateway("/invite/email", {});
    },
    async plan() {
      return contractAnswer(await gateway("/plan"), isPlanView);
    },
    async billing() {
      return contractAnswer(await gateway("/billing"), isBillingView);
    },
    async renew(renews: boolean, reason?: BillingCancelReason) {
      const response = await gateway(
        renews ? "/billing/keep" : "/billing/cancel",
        !renews && reason ? { reason } : {},
      );
      const result = await contractAnswer(response, isBillingRenewing);
      if (result.renews !== renews)
        throw new Error("Refresh to check your renewal date.");
      return result;
    },
    async portal(to: "card" | "invoices", cardBox: boolean) {
      if (kind === "cloud" && serverUrl === cloud && to === "card" && cardBox)
        return cloud + "/?card=1#billing";
      const { url } = await answerOf(await gateway("/billing/stripe", { to }));
      if (typeof url !== "string" || !isStripePortal(url))
        throw new Error(COULDNT_OPEN_STRIPE);
      return url;
    },
  };
}
