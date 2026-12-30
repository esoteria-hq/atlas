// Settings › Computer: Tailscale enterprise private networks and Trusted Private CA certs.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { use, useState } from "react";
import type {
  TailnetAccountView,
  TailscaleSaveParams,
  TailscaleStateResult,
  TrustedCaAddParams,
  TrustedCaListResult,
  TrustedCaView,
} from "../../../contract/generated";
import type { EngineClient } from "../../../shared/engine-client";
import { answerOf } from "../../api";
import { EngineContext } from "../../api/engine-context";
import { Modal, ModalField, ModalText } from "../../components/modal";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { FIELD, Group, NOT_ANSWERED, notSaved, Row, ROWS, useOneChange } from "./settings-parts";

type TailscaleStatus = TailnetAccountView["status"];
export type TailscaleStateView = TailscaleStateResult;
export type TrustedCaListView = TrustedCaListResult;
type TailscaleSaveInput = Omit<TailscaleSaveParams, "request_key">;
type TrustedCaAddInput = Omit<TrustedCaAddParams, "request_key">;

export interface PrivateNetworkApi {
  tailscaleState(): Promise<TailscaleStateView>;
  saveTailscale(params: TailscaleSaveInput): Promise<TailscaleStateView>;
  setDefaultTailscale(id: string): Promise<TailscaleStateView>;
  removeTailscale(id: string): Promise<TailscaleStateView>;
  listCa(): Promise<TrustedCaListView>;
  addCa(params: TrustedCaAddInput): Promise<TrustedCaListView>;
  removeCa(id: string): Promise<TrustedCaListView>;
}

const DEFAULT_CONTROL_URL = "https://controlplane.tailscale.com";
const MAX_TRUSTED_CA_CERTS = 2;
const TAILSCALE_KEY = ["network", "tailscale"] as const;
const CA_KEY = ["network", "ca"] as const;

const EMPTY_TAILSCALE: TailscaleStateView = { accounts: [], default_account_id: null };
const EMPTY_CA: TrustedCaListView = {
  certs: [],
  max_certs: MAX_TRUSTED_CA_CERTS,
  bundle_active: false,
};

const NOOP_PRIVATE_NETWORK_API: PrivateNetworkApi = {
  tailscaleState: async () => EMPTY_TAILSCALE,
  saveTailscale: async () => EMPTY_TAILSCALE,
  setDefaultTailscale: async () => EMPTY_TAILSCALE,
  removeTailscale: async () => EMPTY_TAILSCALE,
  listCa: async () => EMPTY_CA,
  addCa: async () => EMPTY_CA,
  removeCa: async () => EMPTY_CA,
};

const STATUS_BADGE: Record<TailscaleStatus, { label: string; tone: string }> = {
  connected: { label: "Connected", tone: "bg-settled-soft text-settled" },
  pending_admin_approval: { label: "Pending admin approval", tone: "bg-paper-3 text-ink-2" },
  connecting: { label: "Connecting", tone: "bg-paper-3 text-ink-2" },
  auth_failed: { label: "Auth expired", tone: "bg-paper-3 text-ink border border-hair" },
  unreachable: { label: "Unreachable", tone: "bg-paper-3 text-ink border border-hair" },
  disconnected: { label: "Disconnected", tone: "bg-paper-3 text-ink-3" },
};

const SHA256_K = [
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

function rotr(value: number, bits: number): number {
  return (value >>> bits) | (value << (32 - bits));
}

function sha256Hex(bytes: Uint8Array): string {
  const paddedLen = Math.ceil((bytes.length + 9) / 64) * 64;
  const buf = new Uint8Array(paddedLen);
  buf.set(bytes);
  buf[bytes.length] = 0x80;
  const view = new DataView(buf.buffer);
  const bitLen = bytes.length * 8;
  view.setUint32(paddedLen - 8, Math.floor(bitLen / 0x100000000), false);
  view.setUint32(paddedLen - 4, bitLen >>> 0, false);

  let h0 = 0x6a09e667;
  let h1 = 0xbb67ae85;
  let h2 = 0x3c6ef372;
  let h3 = 0xa54ff53a;
  let h4 = 0x510e527f;
  let h5 = 0x9b05688c;
  let h6 = 0x1f83d9ab;
  let h7 = 0x5be0cd19;
  const w = new Uint32Array(64);

  for (let offset = 0; offset < paddedLen; offset += 64) {
    for (let i = 0; i < 16; i += 1) {
      w[i] = view.getUint32(offset + i * 4, false);
    }
    for (let i = 16; i < 64; i += 1) {
      const w15 = w[i - 15] ?? 0;
      const w2 = w[i - 2] ?? 0;
      const w16 = w[i - 16] ?? 0;
      const w7 = w[i - 7] ?? 0;
      const s0 = rotr(w15, 7) ^ rotr(w15, 18) ^ (w15 >>> 3);
      const s1 = rotr(w2, 17) ^ rotr(w2, 19) ^ (w2 >>> 10);
      w[i] = (w16 + s0 + w7 + s1) >>> 0;
    }
    let [a, b, c, d, e, f, g, h] = [h0, h1, h2, h3, h4, h5, h6, h7];
    for (let i = 0; i < 64; i += 1) {
      const s1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
      const ch = (e & f) ^ (~e & g);
      const t1 = (h + s1 + ch + (SHA256_K[i] ?? 0) + (w[i] ?? 0)) >>> 0;
      const s0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const t2 = (s0 + maj) >>> 0;
      h = g;
      g = f;
      f = e;
      e = (d + t1) >>> 0;
      d = c;
      c = b;
      b = a;
      a = (t1 + t2) >>> 0;
    }
    h0 = (h0 + a) >>> 0;
    h1 = (h1 + b) >>> 0;
    h2 = (h2 + c) >>> 0;
    h3 = (h3 + d) >>> 0;
    h4 = (h4 + e) >>> 0;
    h5 = (h5 + f) >>> 0;
    h6 = (h6 + g) >>> 0;
    h7 = (h7 + h) >>> 0;
  }

  const out = [h0, h1, h2, h3, h4, h5, h6, h7];
  const pairs: string[] = [];
  for (const word of out) {
    pairs.push(((word >>> 24) & 0xff).toString(16).padStart(2, "0").toUpperCase());
    pairs.push(((word >>> 16) & 0xff).toString(16).padStart(2, "0").toUpperCase());
    pairs.push(((word >>> 8) & 0xff).toString(16).padStart(2, "0").toUpperCase());
    pairs.push((word & 0xff).toString(16).padStart(2, "0").toUpperCase());
  }
  return pairs.join(":");
}

function extractCommonNameFromDer(der: Uint8Array): string | null {
  // OID 2.5.4.3 (commonName) in DER is: 06 03 55 04 03
  let found: string | null = null;
  for (let i = 0; i + 7 < der.length; i += 1) {
    if (
      der[i] === 0x06 &&
      der[i + 1] === 0x03 &&
      der[i + 2] === 0x55 &&
      der[i + 3] === 0x04 &&
      der[i + 4] === 0x03
    ) {
      const valueTag = der[i + 5];
      const lenByte = der[i + 6] ?? 0;
      if (
        (valueTag === 0x0c || valueTag === 0x13 || valueTag === 0x16) &&
        lenByte > 0 &&
        lenByte < 128 &&
        i + 7 + lenByte <= der.length
      ) {
        const text = new TextDecoder("utf-8", { fatal: false })
          .decode(der.subarray(i + 7, i + 7 + lenByte))
          .trim();
        if (text) found = text;
      }
    }
  }
  return found;
}

interface CaPreview {
  subjectCn: string;
  sha256Fingerprint: string;
}

function inspectCaPem(
  pemText: string,
  fallbackLabel: string,
): { ok: true; preview: CaPreview } | { ok: false; error: string } {
  const trimmed = pemText.trim();
  if (!trimmed) {
    return { ok: false, error: "Paste a PEM-encoded public CA certificate." };
  }
  if (trimmed.toUpperCase().includes("PRIVATE KEY")) {
    return {
      ok: false,
      error: "Private keys are not allowed. Paste only the public CA certificate PEM.",
    };
  }
  const matches = trimmed.match(/-----BEGIN CERTIFICATE-----[\s\S]*?-----END CERTIFICATE-----/g);
  if (!matches || matches.length !== 1) {
    return { ok: false, error: "Provide exactly one PEM certificate block." };
  }
  const b64 = matches[0]
    .replace("-----BEGIN CERTIFICATE-----", "")
    .replace("-----END CERTIFICATE-----", "")
    .replace(/\s+/g, "");
  try {
    const raw = atob(b64);
    const bytes = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i += 1) {
      bytes[i] = raw.charCodeAt(i);
    }
    const subjectCn =
      extractCommonNameFromDer(bytes) ?? (fallbackLabel.trim() || "Private CA certificate");
    return {
      ok: true,
      preview: { subjectCn, sha256Fingerprint: sha256Hex(bytes) },
    };
  } catch {
    return { ok: false, error: "Certificate PEM could not be decoded." };
  }
}

function dnsSummary(account: TailnetAccountView): string {
  const parts: string[] = [];
  if (account.magic_dns_suffix) {
    parts.push(`MagicDNS: ${account.magic_dns_suffix}`);
  }
  if (account.split_dns_domains.length > 0) {
    parts.push(`Split DNS: ${account.split_dns_domains.join(", ")}`);
  }
  return parts.length > 0 ? parts.join(" · ") : "Default tailnet DNS";
}

function formatExpiry(iso: string): string {
  return iso.length >= 10 ? iso.slice(0, 10) : iso;
}

function enginePrivateNetworkApi(engine: EngineClient): PrivateNetworkApi {
  return {
    tailscaleState: () => engine.request("network.tailscale_state", {}),
    saveTailscale: (params) =>
      engine
        .once("network.tailscale_save", {
          id: params.id ?? null,
          label: params.label,
          control_url: params.control_url ?? DEFAULT_CONTROL_URL,
          magic_dns_suffix: params.magic_dns_suffix ?? "",
          split_dns_domains: params.split_dns_domains ?? [],
          is_default: params.is_default ?? false,
          status: params.status ?? "disconnected",
        })
        .then(answerOf),
    setDefaultTailscale: (id) =>
      engine.once("network.tailscale_set_default", { id }).then(answerOf),
    removeTailscale: (id) => engine.once("network.tailscale_remove", { id }).then(answerOf),
    listCa: () => engine.request("network.ca_list", {}),
    addCa: (params) => engine.once("network.ca_add", params).then(answerOf),
    removeCa: (id) => engine.once("network.ca_remove", { id }).then(answerOf),
  };
}

export function PrivateNetworkSection({
  offline,
  api: customApi,
}: {
  offline: boolean;
  api?: PrivateNetworkApi;
}) {
  const engine = use(EngineContext);
  const api = customApi ?? (engine ? enginePrivateNetworkApi(engine) : NOOP_PRIVATE_NETWORK_API);
  const queries = useQueryClient();
  const { one, locked } = useOneChange();

  const tailscaleRead = useQuery({
    queryKey: TAILSCALE_KEY,
    queryFn: () => api.tailscaleState(),
    staleTime: 10_000,
  });
  const caRead = useQuery({
    queryKey: CA_KEY,
    queryFn: () => api.listCa(),
    staleTime: 10_000,
  });

  const tailscale = tailscaleRead.data ?? EMPTY_TAILSCALE;
  const caList = caRead.data ?? EMPTY_CA;
  const [addingTailnet, setAddingTailnet] = useState(false);
  const [addingCa, setAddingCa] = useState(false);

  const handleSetDefault = async (account: TailnetAccountView) => {
    const done = await one(api.setDefaultTailscale(account.id));
    if (!done.ok) {
      toast(notSaved(done.error, { refusals: true }));
      return;
    }
    queries.setQueryData<TailscaleStateView>(TAILSCALE_KEY, done.value);
    toast(`${account.label} is now the default tailnet.`);
  };

  const handleRemoveTailnet = async (account: TailnetAccountView) => {
    const done = await one(api.removeTailscale(account.id));
    if (!done.ok) {
      toast(notSaved(done.error, { refusals: true }));
      return;
    }
    queries.setQueryData<TailscaleStateView>(TAILSCALE_KEY, done.value);
    toast(`Removed ${account.label}.`);
  };

  const handleRemoveCa = async (cert: TrustedCaView) => {
    const done = await one(api.removeCa(cert.id));
    if (!done.ok) {
      toast(notSaved(done.error, { refusals: true }));
      return;
    }
    queries.setQueryData<TrustedCaListView>(CA_KEY, done.value);
    toast(`Removed CA certificate ${cert.subject_cn}.`);
  };

  const atCaLimit = caList.certs.length >= caList.max_certs;

  return (
    <>
      <Group
        title="Private network (Tailscale)"
        action={
          <Button
            size="sm"
            variant="quiet"
            disabled={locked || offline}
            onClick={() => setAddingTailnet((open) => !open)}
          >
            {addingTailnet ? "Cancel" : "Add tailnet"}
          </Button>
        }
      >
        <ul className={ROWS}>
          {offline && (
            <li className="px-sheet py-3 text-faint text-ink-3">
              {NOT_ANSWERED} Private network changes wait until Atlas is back.
            </li>
          )}
          {addingTailnet && (
            <AddTailnetForm
              locked={locked || offline}
              onCancel={() => setAddingTailnet(false)}
              onSave={async (input) => {
                const done = await one(api.saveTailscale(input));
                if (!done.ok) {
                  toast(notSaved(done.error, { refusals: true }));
                  return false;
                }
                queries.setQueryData<TailscaleStateView>(TAILSCALE_KEY, done.value);
                setAddingTailnet(false);
                toast(`Saved tailnet ${input.label}.`);
                return true;
              }}
            />
          )}
          {tailscale.accounts.length === 0 ? (
            <Row
              icon="globe"
              title={<span className="font-normal text-ink-2">No tailnets configured.</span>}
              sub="Tailscale, or your own Headscale server"
            />
          ) : (
            tailscale.accounts.map((account) => {
              const badge = STATUS_BADGE[account.status];
              return (
                <li
                  key={account.id}
                  className="flex flex-wrap items-start justify-between gap-3 px-4 py-4"
                >
                  <div className="flex min-w-[220px] flex-1 flex-col gap-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-body font-medium text-ink">{account.label}</span>
                      {account.is_default && (
                        <span className="inline-flex items-center rounded-[6px] bg-paper-3 px-2 py-0.5 text-faint font-medium text-ink">
                          Default
                        </span>
                      )}
                      <span
                        className={cn(
                          "inline-flex items-center rounded-[6px] px-2 py-0.5 text-faint font-medium",
                          badge.tone,
                        )}
                      >
                        {badge.label}
                      </span>
                      {account.pq_blocker_count > 0 && (
                        <span className="inline-flex items-center rounded-[6px] border border-hair bg-paper px-2 py-0.5 text-faint font-medium text-ink">
                          Post-quantum blocked ({account.pq_blocker_count}{" "}
                          {account.pq_blocker_count === 1 ? "device" : "devices"} &lt; 1.82.0)
                        </span>
                      )}
                    </div>
                    <p className="m-0 font-mono text-faint text-ink-2">{account.control_url}</p>
                    <p className="m-0 text-faint text-ink-3">{dnsSummary(account)}</p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {!account.is_default && (
                      <Button
                        size="sm"
                        variant="quiet"
                        disabled={locked || offline}
                        onClick={() => void handleSetDefault(account)}
                      >
                        Make default
                      </Button>
                    )}
                    <Button
                      size="sm"
                      variant="sever"
                      disabled={locked || offline}
                      onClick={() => void handleRemoveTailnet(account)}
                    >
                      Remove
                    </Button>
                  </div>
                </li>
              );
            })
          )}
        </ul>
      </Group>

      <Group
        title="Trusted private CA certificates"
        sub={`${caList.certs.length} of ${caList.max_certs} installed`}
        action={
          <Button
            size="sm"
            variant="quiet"
            disabled={locked || offline || atCaLimit}
            onClick={() => setAddingCa(true)}
          >
            Add CA certificate
          </Button>
        }
      >
        <ul className={ROWS}>
          {caList.certs.length === 0 ? (
            <Row
              icon="shield"
              title={
                <span className="font-normal text-ink-2">
                  No private CA certificates installed.
                </span>
              }
              sub="For private sites in the Cloud Computer and custom MCP servers"
            />
          ) : (
            caList.certs.map((cert) => (
              <li
                key={cert.id}
                className="flex flex-wrap items-start justify-between gap-3 px-4 py-4"
              >
                <div className="flex min-w-[220px] flex-1 flex-col gap-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-body font-medium text-ink">{cert.subject_cn}</span>
                    {cert.label && cert.label !== cert.subject_cn && (
                      <span className="text-faint text-ink-3">({cert.label})</span>
                    )}
                    <span className="inline-flex items-center rounded-[6px] bg-paper-3 px-2 py-0.5 text-faint text-ink-2">
                      Expires {formatExpiry(cert.not_after)}
                    </span>
                  </div>
                  <p className="m-0 break-all font-mono text-faint text-ink-3">
                    SHA-256: {cert.sha256_fingerprint}
                  </p>
                </div>
                <Button
                  size="sm"
                  variant="sever"
                  disabled={locked || offline}
                  onClick={() => void handleRemoveCa(cert)}
                >
                  Remove
                </Button>
              </li>
            ))
          )}
        </ul>
      </Group>

      {addingCa && (
        <AddCaCertificateDialog
          locked={locked || offline}
          onClose={() => setAddingCa(false)}
          onInstall={async (input) => {
            const done = await one(api.addCa(input));
            if (!done.ok) {
              toast(notSaved(done.error, { refusals: true }));
              return false;
            }
            queries.setQueryData<TrustedCaListView>(CA_KEY, done.value);
            setAddingCa(false);
            toast("Trusted private CA certificate installed.");
            return true;
          }}
        />
      )}
    </>
  );
}

function AddTailnetForm({
  locked,
  onCancel,
  onSave,
}: {
  locked: boolean;
  onCancel: () => void;
  onSave: (input: TailscaleSaveInput) => Promise<boolean>;
}) {
  const [label, setLabel] = useState("");
  const [controlUrl, setControlUrl] = useState(DEFAULT_CONTROL_URL);
  const [magicDnsSuffix, setMagicDnsSuffix] = useState("");
  const [splitDnsText, setSplitDnsText] = useState("");
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    const cleanLabel = label.trim();
    const cleanUrl = controlUrl.trim() || DEFAULT_CONTROL_URL;
    if (!cleanLabel) {
      setError("Tailnet label is required.");
      return;
    }
    if (!cleanUrl.toLowerCase().startsWith("https://")) {
      setError("Control server URL must start with https://.");
      return;
    }
    setError(null);
    const splitDomains = splitDnsText
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean);
    await onSave({
      label: cleanLabel,
      control_url: cleanUrl,
      magic_dns_suffix: magicDnsSuffix.trim(),
      split_dns_domains: splitDomains,
    });
  };

  return (
    <li className="flex flex-col gap-3 px-sheet py-4">
      <div className="grid grid-cols-2 gap-3 max-[560px]:grid-cols-1">
        <label className="flex flex-col gap-1 text-faint text-ink-3">
          <span>Tailnet label</span>
          <input
            type="text"
            aria-label="Tailnet label"
            value={label}
            disabled={locked}
            placeholder="Acme Corp Headscale"
            onChange={(event) => {
              setLabel(event.target.value);
              setError(null);
            }}
            className={cn(FIELD, "w-full")}
          />
        </label>
        <label className="flex flex-col gap-1 text-faint text-ink-3">
          <span>Control server URL</span>
          <input
            type="url"
            aria-label="Control server URL"
            value={controlUrl}
            disabled={locked}
            placeholder={DEFAULT_CONTROL_URL}
            onChange={(event) => {
              setControlUrl(event.target.value);
              setError(null);
            }}
            className={cn(FIELD, "w-full font-mono")}
          />
        </label>
        <label className="flex flex-col gap-1 text-faint text-ink-3">
          <span>MagicDNS suffix</span>
          <input
            type="text"
            aria-label="MagicDNS suffix"
            value={magicDnsSuffix}
            disabled={locked}
            placeholder="tail1234.ts.net"
            onChange={(event) => setMagicDnsSuffix(event.target.value)}
            className={cn(FIELD, "w-full font-mono")}
          />
        </label>
        <label className="flex flex-col gap-1 text-faint text-ink-3">
          <span>Split-DNS domains (comma separated)</span>
          <input
            type="text"
            aria-label="Split-DNS domains"
            value={splitDnsText}
            disabled={locked}
            placeholder="corp.internal, git.internal"
            onChange={(event) => setSplitDnsText(event.target.value)}
            className={cn(FIELD, "w-full font-mono")}
          />
        </label>
      </div>
      {error && (
        <p role="alert" className="m-0 text-meta font-medium text-ink">
          {error}
        </p>
      )}
      <div className="flex flex-wrap items-center justify-end gap-2">
        <Button size="sm" variant="quiet" disabled={locked} onClick={onCancel}>
          Cancel
        </Button>
        <Button size="sm" variant="primary" disabled={locked} onClick={() => void submit()}>
          Save tailnet
        </Button>
      </div>
    </li>
  );
}

function AddCaCertificateDialog({
  locked,
  onClose,
  onInstall,
}: {
  locked: boolean;
  onClose: () => void;
  onInstall: (input: TrustedCaAddInput) => Promise<boolean>;
}) {
  const [label, setLabel] = useState("");
  const [pem, setPem] = useState("");
  const [preview, setPreview] = useState<CaPreview | null>(null);
  const [error, setError] = useState<string | null>(null);

  const review = () => {
    const checked = inspectCaPem(pem, label);
    if (!checked.ok) {
      setPreview(null);
      setError(checked.error);
      return;
    }
    setError(null);
    setPreview(checked.preview);
  };

  const confirmTrust = async () => {
    if (!preview) return;
    await onInstall({ label: label.trim() || preview.subjectCn, pem: pem.trim() });
  };

  return (
    <Modal
      title="Add CA certificate"
      sub={
        <span className="text-faint text-ink-3">
          Human click approval required. Public CA certificates only.
        </span>
      }
      onClose={onClose}
      foot={
        <>
          <Button variant="quiet" disabled={locked} onClick={onClose}>
            Cancel
          </Button>
          {preview ? (
            <Button variant="primary" disabled={locked} onClick={() => void confirmTrust()}>
              Trust CA certificate
            </Button>
          ) : (
            <Button variant="primary" disabled={locked} onClick={review}>
              Review certificate
            </Button>
          )}
        </>
      }
    >
      <ModalField
        label="Certificate label (optional)"
        value={label}
        disabled={locked}
        placeholder="Corporate Root CA"
        onChange={(event) => {
          setLabel(event.target.value);
          setPreview(null);
          setError(null);
        }}
      />
      <ModalText
        label="CA certificate PEM"
        rows={6}
        value={pem}
        disabled={locked}
        placeholder="-----BEGIN CERTIFICATE-----"
        hint="Private keys are rejected. Up to 2 trusted private CAs may be active at once."
        onChange={(event) => {
          setPem(event.target.value);
          setPreview(null);
          setError(null);
        }}
      />
      {error && (
        <p role="alert" className="m-0 text-meta font-medium text-ink">
          {error}
        </p>
      )}
      {preview && (
        <div
          data-testid="ca-cert-preview"
          className="flex flex-col gap-1.5 rounded-paper bg-paper p-3.5 shadow-line"
        >
          <span className="text-faint font-medium text-ink-2">
            Confirm certificate fingerprint before trusting
          </span>
          <div className="text-meta font-medium text-ink">Subject CN: {preview.subjectCn}</div>
          <div className="break-all font-mono text-faint text-ink-3">
            SHA-256: {preview.sha256Fingerprint}
          </div>
        </div>
      )}
    </Modal>
  );
}
