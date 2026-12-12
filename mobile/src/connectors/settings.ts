import { SIGN_IN_HOSTS } from "../../../desktop/src/shared/provider-hosts";
import type {
  ConnectorSetting,
  Provider,
} from "../../../desktop/src/contract/generated";
export function authorizationURL(
  provider: Provider,
  link: string,
  own: string | null,
) {
  const url = new URL(link);
  const hosts = SIGN_IN_HOSTS[provider];
  const allowed =
    hosts === "own_address"
      ? url.hostname === own?.toLowerCase()
      : hosts?.includes(url.hostname);
  if (!allowed || url.username || url.password || url.protocol !== "https:")
    throw new Error("Atlas couldn’t verify the sign-in address.");
  return url.href;
}
export function valuesFor(
  fields: Pick<ConnectorSetting, "id" | "secret">[],
  values: Record<string, string>,
) {
  const settings: Record<string, string> = {},
    secrets: Record<string, string> = {};
  for (const field of fields) {
    const value = values[field.id]?.trim();
    if (value) (field.secret ? secrets : settings)[field.id] = value;
  }
  return { settings, secrets };
}
