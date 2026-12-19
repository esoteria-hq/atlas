// Settings › Safety & spend: Private network (Tailscale) & Trusted Private CA certificates.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { atom } from "nanostores";
import { describe, expect, it } from "vitest";
import { ReachContext } from "../../src/renderer/store/reach";
import type { Reach } from "../../src/shared/reach";
import {
  type PrivateNetworkApi,
  PrivateNetworkSection,
  type TailscaleStateView,
  type TrustedCaListView,
} from "../../src/renderer/app/settings/PrivateNetworkSection";

// Minimal DER containing OID 2.5.4.3 (commonName) = "Acme Root CA" for client preview testing.
function makePreviewPem(cn: string): string {
  const cnBytes = new TextEncoder().encode(cn);
  const der = new Uint8Array(7 + cnBytes.length);
  der.set([0x06, 0x03, 0x55, 0x04, 0x03, 0x0c, cnBytes.length], 0);
  der.set(cnBytes, 7);
  let binary = "";
  for (const byte of der) {
    binary += String.fromCharCode(byte);
  }
  return `-----BEGIN CERTIFICATE-----\n${btoa(binary)}\n-----END CERTIFICATE-----`;
}

function createFakeNetworkApi(
  initialTailscale: TailscaleStateView,
  initialCa: TrustedCaListView,
): {
  api: PrivateNetworkApi;
  calls: string[];
} {
  let tailscale: TailscaleStateView = structuredClone(initialTailscale);
  let ca: TrustedCaListView = structuredClone(initialCa);
  const calls: string[] = [];

  const api: PrivateNetworkApi = {
    tailscaleState: async () => {
      calls.push("network.tailscale_state");
      return structuredClone(tailscale);
    },
    saveTailscale: async (params) => {
      calls.push("network.tailscale_save");
      const id = params.id ?? `ts_${tailscale.accounts.length + 1}`;
      const isDefault = tailscale.accounts.length === 0 || Boolean(params.is_default);
      tailscale = {
        accounts: [
          ...tailscale.accounts.map((a) => ({
            ...a,
            is_default: isDefault ? false : a.is_default,
          })),
          {
            id,
            label: params.label,
            control_url: params.control_url ?? "https://controlplane.tailscale.com",
            magic_dns_suffix: params.magic_dns_suffix ?? "",
            split_dns_domains: params.split_dns_domains ?? [],
            is_default: isDefault,
            status: params.status ?? "disconnected",
            devices: [],
            pq_blocker_count: 0,
            updated_at: 1_700_000_000,
          },
        ],
        default_account_id: isDefault ? id : tailscale.default_account_id,
      };
      return structuredClone(tailscale);
    },
    setDefaultTailscale: async (id) => {
      calls.push(`network.tailscale_set_default:${id}`);
      tailscale = {
        accounts: tailscale.accounts.map((a) => ({ ...a, is_default: a.id === id })),
        default_account_id: id,
      };
      return structuredClone(tailscale);
    },
    removeTailscale: async (id) => {
      calls.push(`network.tailscale_remove:${id}`);
      const next = tailscale.accounts.filter((a) => a.id !== id);
      tailscale = {
        accounts: next,
        default_account_id: next.find((a) => a.is_default)?.id ?? next[0]?.id ?? null,
      };
      return structuredClone(tailscale);
    },
    listCa: async () => {
      calls.push("network.ca_list");
      return structuredClone(ca);
    },
    addCa: async (params) => {
      calls.push("network.ca_add");
      const id = `ca_${ca.certs.length + 1}`;
      ca = {
        certs: [
          ...ca.certs,
          {
            id,
            label: params.label ?? "Private CA",
            subject_cn: params.label ?? "Private CA",
            issuer_cn: params.label ?? "Private CA",
            sha256_fingerprint: "AA:BB:CC:DD",
            not_before: "2026-01-01T00:00:00+00:00",
            not_after: "2027-12-31T00:00:00+00:00",
            created_at: 1_700_000_000,
          },
        ],
        max_certs: ca.max_certs,
        bundle_active: true,
      };
      return structuredClone(ca);
    },
    removeCa: async (id) => {
      calls.push(`network.ca_remove:${id}`);
      const next = ca.certs.filter((c) => c.id !== id);
      ca = {
        certs: next,
        max_certs: ca.max_certs,
        bundle_active: next.length > 0,
      };
      return structuredClone(ca);
    },
  };

  return { api, calls };
}

function renderSection(api: PrivateNetworkApi) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const user = userEvent.setup();
  const view = render(
    <ReachContext
      value={{
        $reach: atom<Reach>("open"),
        $pressHeld: atom(false),
        checkNow: () => new Promise<never>(() => undefined),
      }}
    >
      <QueryClientProvider client={client}>
        <PrivateNetworkSection offline={false} api={api} />
      </QueryClientProvider>
    </ReachContext>,
  );
  return { user, ...view };
}

describe("PrivateNetworkSection", () => {
  it("renders multi-account tailnets with status chips, PQ warning, default switching, removal, and add form", async () => {
    const { api, calls } = createFakeNetworkApi(
      {
        default_account_id: "ts_1",
        accounts: [
          {
            id: "ts_1",
            label: "Corp Primary",
            control_url: "https://controlplane.tailscale.com",
            magic_dns_suffix: "acme.ts.net",
            split_dns_domains: ["corp.internal"],
            is_default: true,
            status: "connected",
            devices: [],
            pq_blocker_count: 2,
            updated_at: 1_700_000_000,
          },
          {
            id: "ts_2",
            label: "Staging Headscale",
            control_url: "https://headscale.staging.internal",
            magic_dns_suffix: "",
            split_dns_domains: ["staging.internal"],
            is_default: false,
            status: "pending_admin_approval",
            devices: [],
            pq_blocker_count: 0,
            updated_at: 1_700_000_010,
          },
        ],
      },
      { certs: [], max_certs: 2, bundle_active: false },
    );

    const { user } = renderSection(api);

    await screen.findByText("Corp Primary");
    expect(screen.getByText("Connected")).toBeInTheDocument();
    expect(screen.getByText("Pending admin approval")).toBeInTheDocument();
    expect(screen.getByText(/Post-quantum blocked \(2 devices < 1\.82\.0\)/)).toBeInTheDocument();
    expect(screen.getByText(/MagicDNS: acme\.ts\.net/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Make default" }));
    await waitFor(() => expect(calls).toContain("network.tailscale_set_default:ts_2"));

    // Add tailnet form validates HTTPS and saves a new account
    await user.click(screen.getByRole("button", { name: "Add tailnet" }));
    await user.type(screen.getByLabelText("Tailnet label"), "Lab Headscale");
    const urlInput = screen.getByLabelText("Control server URL");
    await user.clear(urlInput);
    await user.type(urlInput, "http://insecure.local");
    await user.click(screen.getByRole("button", { name: "Save tailnet" }));
    expect(screen.getByRole("alert")).toHaveTextContent("must start with https://");

    await user.clear(urlInput);
    await user.type(urlInput, "https://headscale.lab.internal");
    await user.type(screen.getByLabelText("Split-DNS domains"), "lab.internal, git.lab.internal");
    await user.click(screen.getByRole("button", { name: "Save tailnet" }));

    await screen.findByText("Lab Headscale");
    expect(calls).toContain("network.tailscale_save");

    // Remove the first tailnet
    const removeButtons = screen.getAllByRole("button", { name: "Remove" });
    const firstRemove = removeButtons[0];
    expect(firstRemove).toBeDefined();
    if (firstRemove) {
      await user.click(firstRemove);
    }
    await waitFor(() => expect(calls).toContain("network.tailscale_remove:ts_1"));
  });

  it("enforces two-step CA review preview, rejects private keys, and disables Add at max 2 certs", async () => {
    const { api, calls } = createFakeNetworkApi(
      { accounts: [], default_account_id: null },
      {
        certs: [
          {
            id: "ca_1",
            label: "Existing Root",
            subject_cn: "Existing Corp Root CA",
            issuer_cn: "Existing Corp Root CA",
            sha256_fingerprint: "11:22:33:44",
            not_before: "2026-01-01T00:00:00+00:00",
            not_after: "2028-01-01T00:00:00+00:00",
            created_at: 1_700_000_000,
          },
        ],
        max_certs: 2,
        bundle_active: true,
      },
    );

    const { user } = renderSection(api);

    await screen.findByText("Existing Corp Root CA");
    expect(screen.getByText(/SHA-256: 11:22:33:44/)).toBeInTheDocument();
    expect(screen.getByText("Expires 2028-01-01")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Add CA certificate" }));
    const dialog = await screen.findByRole("dialog");

    // Reject private key PEM immediately
    const pemBox = within(dialog).getByLabelText("CA certificate PEM");
    await user.click(pemBox);
    await user.paste("-----BEGIN PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----");
    await user.click(within(dialog).getByRole("button", { name: "Review certificate" }));
    expect(within(dialog).getByRole("alert")).toHaveTextContent("Private keys are not allowed");
    expect(calls).not.toContain("network.ca_add");

    // Valid PEM shows parsed CN + SHA-256 preview and requires explicit Trust click
    await user.clear(pemBox);
    await user.click(pemBox);
    await user.paste(makePreviewPem("Acme Staging Root CA"));
    await user.click(within(dialog).getByRole("button", { name: "Review certificate" }));

    const preview = within(dialog).getByTestId("ca-cert-preview");
    expect(preview).toHaveTextContent("Subject CN: Acme Staging Root CA");
    expect(preview).toHaveTextContent(/SHA-256: [0-9A-F]{2}(:[0-9A-F]{2}){31}/);
    expect(calls).not.toContain("network.ca_add");

    await user.click(within(dialog).getByRole("button", { name: "Trust CA certificate" }));
    await waitFor(() => expect(calls).toContain("network.ca_add"));

    // Now at 2 of 2 certs: Add CA certificate button must be disabled
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Add CA certificate" })).toBeDisabled(),
    );
  });
});
