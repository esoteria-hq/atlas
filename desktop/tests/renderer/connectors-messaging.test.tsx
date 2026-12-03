// Messaging setup stays in the connecting drawer: secondary credentials travel privately and
// provider callback instructions are shown once, without entering the connections page copy.
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { KeyProvider } from "../../src/contract/generated";
import type { SavedRead } from "../../src/renderer/api/page-copy";
import { FakeEngine } from "./fake-engine";
import { TWILIO, WHATSAPP_BUSINESS } from "./fake-catalogue";
import { openMainWindow, pickKind, railTo, settle } from "./open-main-window";

const KEY = "private-api-secret";
const AUTH_TOKEN = "private-account-auth-token";
const VERIFY_TOKEN = "one-time-verification-token";
const CALLBACK = "https://atlas.example.com/api/messaging/callback/route-123";
const INSTRUCTIONS = "In Twilio, set your number's incoming-message webhook to this callback URL.";
const ANSWERS: Record<string, string> = {
  api_key_sid: "SK123",
  account_sid: "AC123",
  from_number: "+12025550123",
  waba: "102290129340398",
  phone: "106540352242922",
  app_id: "1234567890",
};

function messagingEngine(connector = TWILIO) {
  const engine = new FakeEngine();
  engine.connectorEntries = [connector, ...engine.connectorEntries];
  engine.appKey(connector.id as KeyProvider, KEY, "+12025550123");
  return engine;
}

async function connect(engine: FakeEngine, savedReads: SavedRead[] = [], connector = TWILIO) {
  const copied: string[] = [];
  const page = await openMainWindow({
    engine,
    bridge: {
      clipboard: {
        readText: async () => copied.at(-1) ?? "",
        writeText: async (text) => {
          copied.push(text);
          return true;
        },
      },
    },
    pageCopy: {
      all: async () => [],
      put: async (read) => void savedReads.push(read),
      drop: async () => undefined,
      clear: async () => undefined,
    },
  });
  await railTo(page.user, /^Connectors/);
  await screen.findByRole("heading", { level: 1, name: "Connectors" });
  await pickKind(page.user, /^Communication/);
  await page.user.click(screen.getByRole("button", { name: `Connect ${connector.name}` }));
  const drawer = screen.getByRole("dialog", { name: `Connect ${connector.name}` });
  await page.user.type(within(drawer).getByLabelText(`${connector.name} key`), KEY);
  for (const setting of connector.settings) {
    const input = within(drawer).getByLabelText(setting.label);
    if (setting.secret) expect(input).toHaveAttribute("type", "password");
    await page.user.type(input, setting.secret ? AUTH_TOKEN : (ANSWERS[setting.id] ?? ""));
  }
  await page.user.click(within(drawer).getByRole("button", { name: /^Connect .* with key$/ }));
  return { ...page, drawer, copied };
}

describe("Messaging connector setup", () => {
  it("posts secondary credentials privately and shows copyable one-time setup outside the page cache", async () => {
    const engine = messagingEngine();
    engine.messagingSetup = {
      callback_url: CALLBACK,
      verification_token: VERIFY_TOKEN,
      routed: true,
      instructions: INSTRUCTIONS,
    };
    const savedReads: SavedRead[] = [];
    const page = await connect(engine, savedReads);

    expect(
      engine.requests
        .filter((request) => request.method === "connection.add_key")
        .map((request) => request.params),
    ).toEqual([
      {
        connector: "twilio",
        key: KEY,
        settings: { api_key_sid: "SK123", account_sid: "AC123", from_number: "+12025550123" },
        secrets: { webhook_auth_token: AUTH_TOKEN },
      },
    ]);
    expect(await within(page.drawer).findByText(INSTRUCTIONS)).toBeInTheDocument();
    expect(within(page.drawer).getByLabelText("Callback URL")).toHaveValue(CALLBACK);
    expect(within(page.drawer).getByLabelText("Callback URL")).toHaveAttribute("readonly");
    // Not on the page, nor in the accessibility tree, until the user shows it.
    const verification = within(page.drawer).getByLabelText("Verification token");
    expect(verification).toHaveTextContent("Hidden");
    expect(page.drawer.textContent).not.toContain(VERIFY_TOKEN);
    await page.user.click(
      within(page.drawer).getByRole("button", { name: "Show verification token" }),
    );
    expect(verification).toHaveTextContent(VERIFY_TOKEN);
    await page.user.click(
      within(page.drawer).getByRole("button", { name: "Hide verification token" }),
    );
    expect(page.drawer.textContent).not.toContain(VERIFY_TOKEN);
    await page.user.click(within(page.drawer).getByRole("button", { name: "Copy callback URL" }));
    expect(page.copied).toEqual([CALLBACK]);
    await page.user.click(
      within(page.drawer).getByRole("button", { name: "Copy verification token" }),
    );
    expect(page.copied).toEqual([CALLBACK, VERIFY_TOKEN]);
    await page.user.click(within(page.drawer).getByRole("button", { name: "Done" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByRole("article", { name: "Twilio" })).toBeInTheDocument();
    await waitFor(() => expect(JSON.stringify(savedReads)).toContain("+12025550123"));
    for (const secret of [KEY, AUTH_TOKEN, VERIFY_TOKEN]) {
      expect(JSON.stringify(engine.connections)).not.toContain(secret);
      expect(JSON.stringify(savedReads)).not.toContain(secret);
      expect(document.body.textContent).not.toContain(secret);
    }
  });

  it("keeps missing-public-callback instructions visible and does not claim inbound is ready", async () => {
    const engine = messagingEngine();
    const instructions =
      "Set Atlas's public callback address before configuring inbound messages in Twilio.";
    engine.messagingSetup = {
      callback_url: null,
      verification_token: null,
      routed: false,
      instructions,
    };
    const page = await connect(engine);
    expect(await within(page.drawer).findByText(instructions)).toBeInTheDocument();
    expect(within(page.drawer).queryByLabelText("Callback URL")).not.toBeInTheDocument();
    expect(within(page.drawer).queryByLabelText("Verification token")).not.toBeInTheDocument();
    expect(within(page.drawer).queryByText(/inbound.*ready/i)).not.toBeInTheDocument();
    await page.user.click(within(page.drawer).getByRole("button", { name: "Done" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("says copying failed when the bridge refuses instead of claiming the token was copied", async () => {
    const engine = messagingEngine();
    engine.messagingSetup = {
      callback_url: CALLBACK,
      verification_token: null,
      routed: true,
      instructions: INSTRUCTIONS,
    };
    const page = await connect(engine);
    await within(page.drawer).findByLabelText("Callback URL");
    window.atlas.clipboard = { readText: async () => "", writeText: async () => false };
    await page.user.click(within(page.drawer).getByRole("button", { name: "Copy callback URL" }));
    expect(await within(page.drawer).findByRole("alert")).toHaveTextContent(
      "Couldn't copy the callback URL",
    );
    expect(page.copied).toEqual([]);
  });
  it("keeps the callback URL and verification token until Done after the engine says connections changed", async () => {
    const engine = messagingEngine(WHATSAPP_BUSINESS);
    engine.messagingSetup = {
      callback_url: CALLBACK,
      verification_token: VERIFY_TOKEN,
      routed: true,
      instructions: INSTRUCTIONS,
    };
    const page = await connect(engine, [], WHATSAPP_BUSINESS);
    await within(page.drawer).findByText(INSTRUCTIONS);
    const reads = () => engine.requests.filter((r) => r.method === "connection.list").length;
    const before = reads();
    act(() => {
      for (const socket of engine.sockets)
        socket.deliver({
          jsonrpc: "2.0",
          method: "event",
          params: { type: "connections.changed", payload: {} },
        });
    });
    await waitFor(() => expect(reads()).toBeGreaterThan(before));
    await settle();
    const drawer = screen.getByRole("dialog", { name: "Connect WhatsApp Business" });
    expect(within(drawer).getByLabelText("Callback URL")).toHaveValue(CALLBACK);
    await page.user.click(within(drawer).getByRole("button", { name: "Show verification token" }));
    expect(within(drawer).getByLabelText("Verification token")).toHaveTextContent(VERIFY_TOKEN);
    await page.user.click(within(drawer).getByRole("button", { name: "Done" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("shows Meta's app setup and drops its verification token when the drawer closes", async () => {
    const engine = messagingEngine(WHATSAPP_BUSINESS);
    const instructions =
      "In your Meta app, configure this callback URL and verification token. Use a dedicated app for this phone number.";
    engine.messagingSetup = {
      callback_url: CALLBACK,
      verification_token: VERIFY_TOKEN,
      routed: true,
      instructions,
    };
    const page = await connect(engine, [], WHATSAPP_BUSINESS);
    expect(await within(page.drawer).findByText(instructions)).toBeInTheDocument();
    expect(within(page.drawer).getByLabelText("Verification token")).toHaveTextContent("Hidden");
    expect(page.drawer.textContent).not.toContain(VERIFY_TOKEN);
    await page.user.click(within(page.drawer).getByRole("button", { name: "Close" }));
    await page.user.click(await screen.findByRole("button", { name: "Manage WhatsApp Business" }));
    const manage = screen.getByRole("dialog", { name: "WhatsApp Business" });
    expect(within(manage).queryByLabelText("Verification token")).not.toBeInTheDocument();
    await page.user.click(within(manage).getByRole("button", { name: "Change how it connects" }));
    expect(within(manage).getByLabelText("Meta App Secret")).toHaveValue("");
    expect(within(manage).getByLabelText("WhatsApp Business key")).toHaveValue("");
  });
});
