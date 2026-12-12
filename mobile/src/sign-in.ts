import { fromByteArray } from "base64-js";
import {
  getRandomBytesAsync,
  digestStringAsync,
  CryptoDigestAlgorithm,
  CryptoEncoding,
} from "expo-crypto";
import { openAuthSessionAsync } from "expo-web-browser";
import { callback, cloud, cloudCode, redeemCloud } from "./connection";

const base64url = (text: string) =>
  text.replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
const nonce = async () =>
  base64url(fromByteArray(await getRandomBytesAsync(32)));
export async function cloudLogin() {
  const [verifier, state] = await Promise.all([nonce(), nonce()]);
  const challenge = base64url(
    await digestStringAsync(CryptoDigestAlgorithm.SHA256, verifier, {
      encoding: CryptoEncoding.BASE64,
    }),
  );
  const params = new URLSearchParams({
    challenge,
    state,
    return: callback,
    name: "iPhone",
  });
  const result = await openAuthSessionAsync(
    cloud + "/desktop/authorize?" + params.toString(),
    callback,
  );
  if (result.type !== "success") return null;
  return redeemCloud(cloudCode(result.url, state), verifier);
}
