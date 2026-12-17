// The composer's shared controls: inline dictation on the engine's /voice/dictate (never the
// capsule), the usage ring's live plan windows and recorded totals, the model and effort
// picker, and the `+` menu.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  ModelKeyProgramsView,
  ModelKeyUsageView,
  ModelKeyView,
  PlanView,
  SubscriptionProgramView,
} from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { MODEL_USAGE_KEY } from "../../src/renderer/api/model-usage";
import {
  ComposerMicButton,
  ComposerModelPicker,
  ComposerPlusMenu,
  ComposerUsageRing,
} from "../../src/renderer/components/composer";
import { createNavigator, NavigatorContext } from "../../src/renderer/store/nav";
import type { EngineClient } from "../../src/shared/engine-client";

type Sent = { method: string; params: unknown };
type Answer = unknown | ((params: unknown) => unknown);

/** An engine that answers each method from `answers` and keeps what it was sent. */
function stubEngine(answers: Record<string, Answer>) {
  const sent: Sent[] = [];
  const listeners = new Set<(event: { type: string }) => void>();
  const answer = async (method: string, params: unknown) => {
    sent.push({ method, params });
    const given = answers[method];
    return typeof given === "function" ? (given as (params: unknown) => unknown)(params) : given;
  };
  const engine = {
    request: answer,
    once: answer,
    onEvent: (listener: (event: { type: string }) => void) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
  return {
    engine: engine as unknown as EngineClient,
    sent,
    emit: (type: string) => {
      for (const listener of listeners) listener({ type });
    },
  };
}

/** What the window's bridge is asked: anything touching the capsule or main's dictation is kept. */
function stubBridge(extra: Record<string, unknown> = {}) {
  const capsuleCalls: string[] = [];
  const recording = (area: string) =>
    new Proxy(
      {},
      {
        get: (_target, key) => () => {
          capsuleCalls.push(`${area}.${String(key)}`);
        },
      },
    );
  Reflect.set(window, "atlas", {
    connection: async () => ({ serverUrl: "http://engine.test", token: "secret-token" }),
    capsule: recording("capsule"),
    dictate: recording("dictate"),
    compose: recording("compose"),
    ...extra,
  });
  return { capsuleCalls };
}

function mount(ui: ReactNode, engine: EngineClient) {
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const navigator = createNavigator();
  const rendered = render(
    <QueryClientProvider client={queries}>
      <EngineContext value={engine}>
        <NavigatorContext value={navigator}>{ui}</NavigatorContext>
      </EngineContext>
    </QueryClientProvider>,
  );
  return { ...rendered, navigator, queries, user: userEvent.setup() };
}

afterEach(() => {
  Reflect.deleteProperty(window, "atlas");
});

// --- Dictation ---------------------------------------------------------------------------------

class FakeVoiceSocket {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSED = 3;
  static all: FakeVoiceSocket[] = [];
  readyState = FakeVoiceSocket.CONNECTING;
  binaryType = "blob";
  readonly sent: (string | ArrayBuffer)[] = [];
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: (() => void) | null = null;
  onmessage: ((message: { data: unknown }) => void) | null = null;

  constructor(
    readonly url: string,
    readonly protocols: string[],
  ) {
    FakeVoiceSocket.all.push(this);
    queueMicrotask(() => {
      this.readyState = FakeVoiceSocket.OPEN;
      this.onopen?.();
    });
  }

  send(frame: string | ArrayBuffer) {
    this.sent.push(frame);
  }

  close() {
    if (this.readyState === FakeVoiceSocket.CLOSED) return;
    this.readyState = FakeVoiceSocket.CLOSED;
    this.onclose?.();
  }

  frames(): Record<string, unknown>[] {
    return this.sent
      .filter((frame): frame is string => typeof frame === "string")
      .map((frame) => JSON.parse(frame) as Record<string, unknown>);
  }

  audio(): ArrayBuffer[] {
    return this.sent.filter((frame): frame is ArrayBuffer => frame instanceof ArrayBuffer);
  }

  hear(event: Record<string, unknown>) {
    act(() => this.onmessage?.({ data: JSON.stringify(event) }));
  }
}

function stubMicrophone() {
  const worklet: { port: { onmessage: ((event: { data: unknown }) => void) | null } } = {
    port: { onmessage: null },
  };
  const trackStop = vi.fn();
  const contextClose = vi.fn(async () => undefined);
  const getUserMedia = vi.fn(async () => ({ getTracks: () => [{ stop: trackStop }] }));
  const enumerateDevices = vi.fn(async () => [
    { kind: "audioinput", deviceId: "default", label: "Default" },
    { kind: "audioinput", deviceId: "usb-1", label: "USB Mic" },
  ]);
  const sampleRates: unknown[] = [];
  vi.stubGlobal(
    "AudioContext",
    class {
      state = "running";
      audioWorklet = { addModule: async () => undefined };
      constructor(options: unknown) {
        sampleRates.push(options);
      }
      createMediaStreamSource() {
        return { connect: () => undefined, disconnect: () => undefined };
      }
      resume = async () => undefined;
      close = contextClose;
    },
  );
  vi.stubGlobal(
    "AudioWorkletNode",
    class {
      port = { onmessage: null, postMessage: () => undefined };
      constructor(_context: unknown, name: string) {
        expect(name).toBe("pcm-capture");
        worklet.port = this.port;
      }
    },
  );
  vi.stubGlobal("navigator", {
    ...navigator,
    mediaDevices: { getUserMedia, enumerateDevices },
  });
  FakeVoiceSocket.all = [];
  vi.stubGlobal("WebSocket", FakeVoiceSocket);
  return {
    getUserMedia,
    trackStop,
    contextClose,
    sampleRates,
    speak: (samples: number, value = 0.3) =>
      act(() => {
        worklet.port.onmessage?.({
          data: { kind: "audio", takeId: "composer", pcm: new Float32Array(samples).fill(value) },
        });
      }),
  };
}

async function openedSocket(): Promise<FakeVoiceSocket> {
  await waitFor(() => expect(FakeVoiceSocket.all).toHaveLength(1));
  const socket = FakeVoiceSocket.all[0];
  if (!socket) throw new Error("no voice socket");
  await screen.findByRole("button", { name: "Stop dictating" });
  return socket;
}

describe("ComposerMicButton", () => {
  it("dictates on the engine's /voice/dictate and types the final words in, never the capsule", async () => {
    const mic = stubMicrophone();
    const { capsuleCalls } = stubBridge();
    const onTranscript = vi.fn();
    const { engine } = stubEngine({});
    const { user } = mount(<ComposerMicButton onTranscript={onTranscript} />, engine);

    await user.click(screen.getByRole("button", { name: "Dictate" }));
    const socket = await openedSocket();
    expect(socket.url).toBe("ws://engine.test/voice/dictate");
    expect(socket.protocols.some((protocol) => protocol.includes("secret-token"))).toBe(true);
    expect(socket.frames()[0]).toMatchObject({ type: "start", app: "Atlas composer" });
    expect(typeof socket.frames()[0]?.["take_id"]).toBe("string");
    expect(mic.sampleRates).toEqual([{ sampleRate: 16_000 }]);
    expect(screen.getByRole("button", { name: "Stop dictating" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByRole("status")).toHaveTextContent("Listening");

    mic.speak(800);
    expect(socket.audio()).toHaveLength(1);
    expect(socket.audio()[0]?.byteLength).toBe(1600);

    socket.hear({ type: "transcript.partial", text: "book the" });
    expect(screen.getByText("book the")).toBeInTheDocument();

    mic.speak(100);
    await user.click(screen.getByRole("button", { name: "Stop dictating" }));
    // The tail under 50 ms goes before the stop, so the last word is heard.
    expect(socket.audio()).toHaveLength(2);
    expect(socket.frames().at(-1)).toEqual({ type: "stop" });
    expect(mic.trackStop).toHaveBeenCalled();
    expect(mic.contextClose).toHaveBeenCalled();
    expect(onTranscript).not.toHaveBeenCalled();

    socket.hear({ type: "transcript.final", text: " book the flight " });
    await waitFor(() => expect(onTranscript).toHaveBeenCalledWith("book the flight"));
    expect(socket.frames().at(-1)).toEqual({ type: "outcome", outcome: "typed" });
    expect(socket.readyState).toBe(FakeVoiceSocket.CLOSED);
    expect(await screen.findByRole("button", { name: "Dictate" })).toBeEnabled();
    expect(capsuleCalls).toEqual([]);
  });

  it("listens on the microphone the user chose in Settings", async () => {
    const mic = stubMicrophone();
    stubBridge({
      audio: {
        read: async () => ({ microphones: [{ kind: "device", name: "USB Mic" }], meetings: null }),
      },
    });
    const { engine } = stubEngine({});
    const { user } = mount(<ComposerMicButton onTranscript={() => undefined} />, engine);
    await user.click(screen.getByRole("button", { name: "Dictate" }));
    await openedSocket();
    expect(mic.getUserMedia).toHaveBeenCalledWith({
      audio: expect.objectContaining({ deviceId: { exact: "usb-1" } }) as unknown,
    });
  });

  it("reports an empty take as empty and types nothing", async () => {
    stubMicrophone();
    stubBridge();
    const onTranscript = vi.fn();
    const { engine } = stubEngine({});
    const { user } = mount(<ComposerMicButton onTranscript={onTranscript} />, engine);
    await user.click(screen.getByRole("button", { name: "Dictate" }));
    const socket = await openedSocket();
    await user.click(screen.getByRole("button", { name: "Stop dictating" }));
    socket.hear({ type: "transcript.final", text: "" });
    await screen.findByRole("button", { name: "Dictate" });
    expect(socket.frames().at(-1)).toEqual({ type: "outcome", outcome: "empty" });
    expect(onTranscript).not.toHaveBeenCalled();
  });

  it("ends the take cleanly on the engine's error frame", async () => {
    const mic = stubMicrophone();
    stubBridge();
    const onTranscript = vi.fn();
    const { engine } = stubEngine({});
    const { user } = mount(<ComposerMicButton onTranscript={onTranscript} />, engine);
    await user.click(screen.getByRole("button", { name: "Dictate" }));
    const socket = await openedSocket();
    socket.hear({ type: "error", code: "stt_key_refused" });
    expect(await screen.findByRole("button", { name: "Dictate" })).toBeEnabled();
    expect(mic.trackStop).toHaveBeenCalled();
    expect(socket.readyState).toBe(FakeVoiceSocket.CLOSED);
    expect(onTranscript).not.toHaveBeenCalled();
  });

  it("lets the microphone and socket go when the box goes away", async () => {
    const mic = stubMicrophone();
    stubBridge();
    const { engine } = stubEngine({});
    const { user, unmount } = mount(<ComposerMicButton onTranscript={() => undefined} />, engine);
    await user.click(screen.getByRole("button", { name: "Dictate" }));
    const socket = await openedSocket();
    unmount();
    expect(socket.frames().at(-1)).toEqual({ type: "cancel" });
    expect(socket.readyState).toBe(FakeVoiceSocket.CLOSED);
    expect(mic.trackStop).toHaveBeenCalled();
    expect(mic.contextClose).toHaveBeenCalled();
  });

  it("uses the website's own voice where the window has one", async () => {
    stubMicrophone();
    const stop = vi.fn(async () => "from the website");
    const dictate = vi.fn(async () => ({ stop, cancel: vi.fn() }));
    const { capsuleCalls } = stubBridge({ voice: { dictate, compose: vi.fn() } });
    const onTranscript = vi.fn();
    const { engine } = stubEngine({});
    const { user } = mount(<ComposerMicButton onTranscript={onTranscript} />, engine);
    await user.click(screen.getByRole("button", { name: "Dictate" }));
    await user.click(await screen.findByRole("button", { name: "Stop dictating" }));
    await waitFor(() => expect(onTranscript).toHaveBeenCalledWith("from the website"));
    expect(dictate).toHaveBeenCalledTimes(1);
    expect(FakeVoiceSocket.all).toHaveLength(0);
    expect(capsuleCalls).toEqual([]);
  });
});

// --- Usage ring --------------------------------------------------------------------------------

const ZERO = { input_tokens: 0, cached_tokens: 0, output_tokens: 0, cost_usd: 0, calls: 0 };
const nowSeconds = () => Math.floor(Date.now() / 1000);

function usageOf(overrides: Partial<ModelKeyUsageView>): ModelKeyUsageView {
  return {
    use: "own-key",
    source: {
      provider: null,
      model: null,
      effort: "high",
      subscription_plan: null,
    },
    windows: [],
    today: ZERO,
    week: ZERO,
    session: null,
    limit: null,
    ...overrides,
  };
}

async function openUsage(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole("button", { name: "Model usage" }));
  return screen.findByRole("dialog", { name: "Model usage" });
}

describe("ComposerUsageRing", () => {
  it("shows a ChatGPT plan's live 5-hour and 7-day windows with when each resets", async () => {
    stubBridge();
    const weekResets = nowSeconds() + 4 * 86_400;
    const usage = usageOf({
      use: "chatgpt-subscription",
      source: { provider: null, model: null, effort: "high", subscription_plan: "Pro" },
      windows: [
        {
          key: "primary",
          label: "5-hour window",
          used_percent: 28.4,
          resets_at: nowSeconds() + 2 * 3600 + 14 * 60 + 30,
          status: "ok",
          window_minutes: 300,
          updated_at: nowSeconds(),
        },
        {
          key: "secondary",
          label: "7-day window",
          used_percent: 14,
          resets_at: weekResets,
          status: "ok",
          window_minutes: 10_080,
          updated_at: nowSeconds(),
        },
      ],
      today: { ...ZERO, input_tokens: 9_000, output_tokens: 1_000 },
      week: { ...ZERO, input_tokens: 120_000, output_tokens: 30_000 },
      session: { ...ZERO, input_tokens: 2_000, output_tokens: 500 },
    });
    const { engine, sent } = stubEngine({ "model_key.usage": usage });
    const { user } = mount(<ComposerUsageRing sessionId="s-1" />, engine);

    const ring = await screen.findByRole("button", { name: "Model usage" });
    expect(ring).toHaveAttribute("data-used", "28");
    expect(ring).toHaveTextContent("");
    expect(sent).toContainEqual({ method: "model_key.usage", params: { session_id: "s-1" } });

    const popover = await openUsage(user);
    const weekday = new Date(weekResets * 1000).toLocaleDateString("en-US", {
      weekday: "short",
    });
    expect(within(popover).getByText("ChatGPT plan (Pro)")).toBeInTheDocument();
    expect(
      within(popover).getByText("5-hour window: 28% used · resets in 2h 14m"),
    ).toBeInTheDocument();
    expect(
      within(popover).getByText(`7-day window: 14% used · resets ${weekday}`),
    ).toBeInTheDocument();
    expect(within(popover).getByRole("progressbar", { name: "5-hour window" })).toHaveAttribute(
      "aria-valuenow",
      "28",
    );
    expect(within(popover).getByText("10K tokens")).toBeInTheDocument();
    expect(within(popover).getByText("150K tokens")).toBeInTheDocument();
    expect(within(popover).getByText("2.5K tokens")).toBeInTheDocument();
    expect(within(popover).getByText("This chat")).toBeInTheDocument();
  });

  it("shows a Claude plan's windows nearly used up and reached, with the ring full", async () => {
    stubBridge();
    const usage = usageOf({
      use: "claude-subscription",
      windows: [
        {
          key: "five_hour",
          label: "5-hour window",
          used_percent: 100,
          resets_at: nowSeconds() + 40 * 60 + 30,
          status: "reached",
          updated_at: nowSeconds(),
        },
        {
          key: "seven_day",
          label: "7-day window",
          used_percent: 86,
          resets_at: null,
          status: "warning",
          updated_at: nowSeconds(),
        },
      ],
      limit: {
        resets_at: null,
        message: "You've reached your Claude limit.",
      },
    });
    const { engine } = stubEngine({ "model_key.usage": usage });
    const { user } = mount(<ComposerUsageRing />, engine);
    expect(await screen.findByRole("button", { name: "Model usage" })).toHaveAttribute(
      "data-used",
      "100",
    );
    const popover = await openUsage(user);
    expect(within(popover).getByText("Claude plan")).toBeInTheDocument();
    expect(
      within(popover).getByText("5-hour window: 100% used · resets in 40m · Limit reached"),
    ).toBeInTheDocument();
    expect(
      within(popover).getByText("7-day window: 86% used · Nearly used up"),
    ).toBeInTheDocument();
    expect(within(popover).getByText("You've reached your Claude limit.")).toBeInTheDocument();
  });

  it("says live quota comes after the next reply when a plan hasn't reported one", async () => {
    stubBridge();
    const usage = usageOf({
      use: "chatgpt-subscription",
      today: { ...ZERO, input_tokens: 700, output_tokens: 50 },
    });
    const { engine } = stubEngine({ "model_key.usage": usage });
    const { user } = mount(<ComposerUsageRing />, engine);
    const popover = await openUsage(user);
    expect(
      within(popover).getByText("Live quota appears after your next reply."),
    ).toBeInTheDocument();
    expect(within(popover).getByText("750 tokens")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Model usage" })).toHaveAttribute("data-used", "0");
  });

  it("shows Atlas AI's weekly allowance from the Plan and opens Billing", async () => {
    const plan: PlanView = {
      plan: "full",
      kind: "paid",
      until: null,
      since: null,
      kept_until: null,
      ended_at: null,
      renews: true,
      payment_failed: false,
      works_until: null,
      manage: "",
      price: null,
      can_pay: true,
    };
    stubBridge({ account: { plan: async () => plan } });
    const usage = usageOf({
      use: "atlas-key",
      today: { ...ZERO, input_tokens: 4_000, output_tokens: 1_000, cost_usd: 0.12 },
    });
    const { engine } = stubEngine({ "model_key.usage": usage });
    const { user, navigator } = mount(<ComposerUsageRing />, engine);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Model usage" })).toHaveAttribute(
        "data-used",
        "100",
      ),
    );
    const popover = await openUsage(user);
    expect(within(popover).getByText("Atlas AI")).toBeInTheDocument();
    expect(within(popover).getByText("Weekly allowance used up · Paid plan")).toBeInTheDocument();
    expect(within(popover).getByText("5K tokens · $0.12")).toBeInTheDocument();
    await user.click(within(popover).getByRole("button", { name: "Billing & usage →" }));
    expect(navigator.$nav.get()).toMatchObject({ section: "settings", tab: "billing" });
  });

  it("shows an own key's recorded tokens and spend, and reads again when a reply finishes", async () => {
    stubBridge();
    let spent = 0.42;
    const { engine, sent, emit } = stubEngine({
      "model_key.usage": () =>
        usageOf({
          use: "own-key",
          source: { provider: "openai", model: null, effort: "high", subscription_plan: null },
          today: { ...ZERO, input_tokens: 12_000, output_tokens: 3_400, cost_usd: spent },
          week: { ...ZERO, input_tokens: 80_000, output_tokens: 20_000, cost_usd: 2.5 },
          session: { ...ZERO, input_tokens: 100, output_tokens: 20, cost_usd: 0.004 },
        }),
    });
    const { user, queries } = mount(<ComposerUsageRing sessionId="s-2" />, engine);
    const popover = await openUsage(user);
    expect(within(popover).getByText("Your openai key")).toBeInTheDocument();
    expect(within(popover).getByText("15.4K tokens · $0.42")).toBeInTheDocument();
    expect(within(popover).getByText("100K tokens · $2.50")).toBeInTheDocument();
    expect(within(popover).getByText("120 tokens · <$0.01")).toBeInTheDocument();
    expect(within(popover).getByRole("button", { name: "Model settings →" })).toBeInTheDocument();

    const asked = sent.filter((each) => each.method === "model_key.usage").length;
    spent = 0.97;
    act(() => emit("message.complete"));
    await waitFor(() => expect(within(popover).getByText("15.4K tokens · $0.97")).toBeVisible());
    expect(sent.filter((each) => each.method === "model_key.usage").length).toBe(asked + 1);
    expect(queries.getQueryData(MODEL_USAGE_KEY("s-2"))).toMatchObject({ use: "own-key" });
  });
});

// --- Model picker ------------------------------------------------------------------------------

function programOf(choices: { name: string; shown: string }[]): SubscriptionProgramView {
  return {
    state: "signed-in",
    account: null,
    atlas: null,
    install: "",
    sign_in: "",
    models: choices.map((choice) => choice.name),
    model_choices: choices.map((choice, index) => ({
      ...choice,
      recommended: index === 0,
      efforts: null,
    })),
    models_listed: true,
  };
}

function modelKeyOf(overrides: Partial<ModelKeyView>): ModelKeyView {
  return {
    use: "own-key",
    plan: "own-key",
    provider: null,
    model: null,
    saved_at: null,
    refused: null,
    address: null,
    notes: [],
    providers: [],
    subscription: null,
    effort: "high",
    recipients: [],
    ...overrides,
  };
}

describe("ComposerModelPicker", () => {
  it("switches a ChatGPT plan's model and the reasoning effort", async () => {
    stubBridge();
    let view = modelKeyOf({
      use: "chatgpt-subscription",
      subscription: {
        name: "chatgpt",
        since: 1,
        sign_in: "program",
        in_config: false,
        note: null,
        model: "gpt-a",
      },
    });
    const programs: ModelKeyProgramsView = {
      claude: programOf([]),
      chatgpt: programOf([
        { name: "gpt-a", shown: "GPT A" },
        { name: "gpt-b", shown: "GPT B" },
      ]),
    };
    const { engine, sent } = stubEngine({
      "model_key.get": () => view,
      "model_key.programs": programs,
      "model_key.set_effort": (params: unknown) => {
        view = { ...view, ...(params as Pick<ModelKeyView, "effort">) };
        return view;
      },
      "model_key.use_subscription": () => view,
    });
    const { user, navigator } = mount(<ComposerModelPicker />, engine);

    const trigger = await screen.findByRole("button", { name: "Model and reasoning effort" });
    await waitFor(() => expect(trigger).toHaveTextContent("GPT A"));
    expect(trigger).toHaveTextContent("High");

    await user.click(trigger);
    const efforts = await screen.findByRole("radiogroup", { name: "Reasoning effort" });
    expect(
      within(efforts)
        .getAllByRole("radio")
        .map((radio) => radio.textContent),
    ).toEqual(["Low", "Medium", "High", "Max"]);
    expect(within(efforts).getByRole("radio", { name: "High" })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    await user.click(within(efforts).getByRole("radio", { name: "Low" }));
    await waitFor(() =>
      expect(sent).toContainEqual({ method: "model_key.set_effort", params: { effort: "low" } }),
    );
    await waitFor(() => expect(trigger).toHaveTextContent("Low"));

    const models = screen.getByRole("radiogroup", { name: "Model" });
    expect(within(models).getByRole("radio", { name: "GPT A" })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    await user.click(within(models).getByRole("radio", { name: "GPT B" }));
    await waitFor(() =>
      expect(sent).toContainEqual({
        method: "model_key.use_subscription",
        params: { name: "chatgpt", model: "gpt-b" },
      }),
    );

    await user.click(screen.getByRole("button", { name: "Model settings →" }));
    expect(navigator.$nav.get()).toMatchObject({ section: "settings", tab: "model" });
  });

  it("switches an own key's model among its provider's models, keeping the saved key", async () => {
    stubBridge();
    const view = modelKeyOf({
      use: "own-key",
      provider: "openai",
      model: "gpt-x",
      providers: [
        {
          name: "openai",
          shown: "OpenAI",
          models: ["gpt-x", "gpt-y"],
          keys_page: null,
          free_tier: null,
        },
      ],
    });
    const { engine, sent } = stubEngine({
      "model_key.get": view,
      "model_key.models": { models: [], listed: false },
      "model_key.save": view,
    });
    const { user } = mount(<ComposerModelPicker />, engine);
    await user.click(await screen.findByRole("button", { name: "Model and reasoning effort" }));
    const models = await screen.findByRole("radiogroup", { name: "Model" });
    await user.click(within(models).getByRole("radio", { name: "gpt-y" }));
    await waitFor(() =>
      expect(sent).toContainEqual({
        method: "model_key.save",
        params: { provider: "openai", model: "gpt-y", key: null },
      }),
    );
    expect(sent.some((each) => each.method === "model_key.programs")).toBe(false);
  });

  it("loads the full live provider model catalog on open, filters it, and switches models", async () => {
    stubBridge();
    const view = modelKeyOf({
      use: "own-key",
      provider: "openai",
      model: "gpt-5.4-mini",
      providers: [
        {
          name: "openai",
          shown: "OpenAI",
          models: ["gpt-5.4", "gpt-5.4-mini"],
          keys_page: null,
          free_tier: null,
        },
      ],
    });
    const liveCatalog = [
      "gpt-5.4",
      "gpt-5.4-mini",
      "gpt-5.4-nano",
      "o3",
      "o4-mini",
      "gpt-4.1",
      "gpt-4.1-mini",
      "gpt-4.1-nano",
    ].map((name, index) => ({ name, shown: name, recommended: index < 2, efforts: null }));
    const { engine, sent } = stubEngine({
      "model_key.get": view,
      "model_key.models": { models: liveCatalog, listed: true },
      "model_key.save": view,
    });
    const { user } = mount(<ComposerModelPicker />, engine);

    // Live catalog is only queried once the user opens the picker.
    const trigger = await screen.findByRole("button", { name: "Model and reasoning effort" });
    expect(sent.some((each) => each.method === "model_key.models")).toBe(false);

    await user.click(trigger);
    const filter = await screen.findByRole("textbox", { name: "Filter models" });
    const models = screen.getByRole("radiogroup", { name: "Model" });
    expect(within(models).getByRole("radio", { name: "o4-mini" })).toBeInTheDocument();

    await user.type(filter, "o4");
    expect(
      within(models)
        .getAllByRole("radio")
        .map((radio) => radio.textContent),
    ).toEqual(["o4-mini"]);

    await user.click(within(models).getByRole("radio", { name: "o4-mini" }));
    await waitFor(() =>
      expect(sent).toContainEqual({
        method: "model_key.save",
        params: { provider: "openai", model: "o4-mini", key: null },
      }),
    );
  });
});

// --- Plus menu ---------------------------------------------------------------------------------

describe("ComposerPlusMenu", () => {
  it("attaches a file, inserts a skill and mentions a file", async () => {
    stubBridge();
    const onAttachFile = vi.fn();
    const onInsertSkill = vi.fn();
    const onMentionFile = vi.fn();
    const { engine } = stubEngine({});
    const { user } = mount(
      <ComposerPlusMenu
        onAttachFile={onAttachFile}
        onInsertSkill={onInsertSkill}
        onMentionFile={onMentionFile}
      />,
      engine,
    );
    const plus = screen.getByRole("button", { name: "Add attachment or skill" });

    await user.click(plus);
    await user.click(await screen.findByRole("menuitem", { name: "Attach file or image" }));
    expect(onAttachFile).toHaveBeenCalledTimes(1);

    await user.click(plus);
    await user.click(await screen.findByRole("menuitem", { name: /Insert skill/ }));
    expect(onInsertSkill).toHaveBeenCalledTimes(1);

    await user.click(plus);
    await user.click(await screen.findByRole("menuitem", { name: /Mention file/ }));
    expect(onMentionFile).toHaveBeenCalledTimes(1);
  });

  it("leaves out Mention file where the box can't mention files", async () => {
    stubBridge();
    const { engine } = stubEngine({});
    const { user } = mount(
      <ComposerPlusMenu onAttachFile={() => undefined} onInsertSkill={() => undefined} />,
      engine,
    );
    await user.click(screen.getByRole("button", { name: "Add attachment or skill" }));
    await screen.findByRole("menuitem", { name: "Attach file or image" });
    expect(screen.queryByRole("menuitem", { name: /Mention file/ })).toBeNull();
  });
});
