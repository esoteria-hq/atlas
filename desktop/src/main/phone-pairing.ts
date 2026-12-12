import { clientHeaders } from "../shared/client-version";
import { isRecord, readJson } from "../shared/narrow";
import {
  type DeviceList,
  type PairedDevice,
  phoneAddress,
  type PhoneCode,
} from "../shared/phone-pairing";
import { phonePairingEdge } from "../preload/edges/phone-pairing";
import { answer } from "./answer";
import { CLIENT_FILE, readConnection } from "./connection";

const DEVICE_ID = /^[a-f0-9]{12}$/;

interface PairingPorts {
  readonly clientFile: string;
  fetch(url: string, init: RequestInit): Promise<Response>;
}

export function phonePairing(ports: PairingPorts) {
  async function request(path: string, method: string, body?: string): Promise<unknown> {
    const server = readConnection(ports.clientFile);
    if (!server?.selfHosted || !server.token) throw new Error("Sign in to your self-hosted Atlas.");
    // The address for the phone is only ticket data. Never send the desktop key there.
    const response = await ports.fetch(server.serverUrl + "/pairing/" + path, {
      method,
      headers: { ...clientHeaders(server.token), "Content-Type": "application/json" },
      redirect: "error",
      signal: AbortSignal.timeout(5_000),
      ...(body && { body }),
    });
    if (response.status !== (method === "DELETE" ? 204 : 200))
      throw new Error("Atlas couldn't complete the request.");
    return readJson(await response.text());
  }
  return {
    async list(): Promise<DeviceList> {
      const result = await request("devices", "GET");
      if (
        !isRecord(result) ||
        !Array.isArray(result.devices) ||
        typeof result.can_manage !== "boolean"
      )
        throw new Error("Atlas couldn't list devices.");
      if (!result.can_manage) return { canManage: false };
      const devices = result.devices.map((item: unknown): PairedDevice => {
        if (
          !isRecord(item) ||
          typeof item.id !== "string" ||
          !DEVICE_ID.test(item.id) ||
          typeof item.name !== "string" ||
          typeof item.created_at !== "string"
        )
          throw new Error("Atlas couldn't read a device.");
        return { id: item.id, name: item.name, createdAt: item.created_at };
      });
      return { canManage: true, devices };
    },

    async revoke(id: string): Promise<void> {
      if (typeof id !== "string" || !DEVICE_ID.test(id)) throw new Error("Invalid device.");
      await request("devices/" + id, "DELETE");
    },

    async issue(address: string): Promise<PhoneCode> {
      const start = Date.now();
      const serverUrl = typeof address === "string" && phoneAddress(address);
      if (!serverUrl) throw new Error("Use an HTTPS address your phone can reach.");
      const answer = await request("tickets", "POST", JSON.stringify({ server_url: serverUrl }));
      if (
        !isRecord(answer) ||
        typeof answer.code !== "string" ||
        !/^atlas_pair1_[a-zA-Z0-9_-]+$/.test(answer.code) ||
        typeof answer.expires_in !== "number" ||
        !(answer.expires_in > 0 && answer.expires_in <= 300)
      )
        throw new Error("Atlas couldn't make a Connect code.");
      return { code: answer.code, expiresAt: start + answer.expires_in * 1000 };
    },
  };
}

export function answerPhonePairing(): void {
  const phone = phonePairing({ clientFile: CLIENT_FILE, fetch });
  answer(phonePairingEdge, {
    list: () => phone.list(),
    issue: (_event, address) => phone.issue(address),
    revoke: (_event, id) => phone.revoke(id),
  });
}
