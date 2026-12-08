// Settings › What Atlas brings you: ambient event filter and self-hosted real-time webhooks.
import { type FormEvent, useState } from "react";
import type { BringingDecision, BringingWebhooks } from "../../../contract/generated";
import type { DecisionProvider, useBringingChange, WebhookMode } from "../../api/bringing";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { FIELD, Group, NOTE, Row, ROWS } from "./settings-parts";

type Change = ReturnType<typeof useBringingChange>;

const DECISION_OPTIONS: readonly (readonly [
  provider: DecisionProvider,
  name: string,
  line: string,
])[] = [
  ["auto", "Automatic", "Uses TypeSafe Jev when a key is set, otherwise your language model."],
  ["llm", "Your language model", "Filters noisy app changes with your configured model."],
  ["typesafe", "TypeSafe Jev", "Uses TypeSafe's Jev classifier when a TypeSafe key is configured."],
  ["off", "Off", "Every app change wakes Atlas without filtering."],
];

const WEBHOOK_MODES: readonly (readonly [mode: WebhookMode, label: string])[] = [
  ["auto", "Automatic"],
  ["relay", "Webhook relay"],
  ["direct", "Direct HTTPS"],
  ["off", "Polling only"],
];

function decisionSummary(decision: BringingDecision): string {
  if (decision.effective === "typesafe") return "Active: TypeSafe Jev";
  if (decision.effective === "llm") return "Active: your language model";
  return "Active: off";
}

function webhookSummary(webhooks: BringingWebhooks): string {
  if (webhooks.effective === "direct") return "Active: direct HTTPS";
  if (webhooks.effective === "relay") {
    return webhooks.relay_connected ? "Active: relay connected" : "Active: relay connecting…";
  }
  return "Active: polling only";
}

export function EventFilterGroup({
  decision,
  locked,
  run,
}: {
  decision: BringingDecision;
  locked: boolean;
  run: Change;
}) {
  return (
    <Group anchor="bringing-decision" title="Event filter" sub={decisionSummary(decision)}>
      <ul role="radiogroup" aria-label="Event filter" className={ROWS}>
        {DECISION_OPTIONS.map(([value, name, line]) => (
          <li key={value}>
            <button
              type="button"
              role="radio"
              aria-checked={decision.provider === value}
              disabled={locked}
              onClick={() =>
                decision.provider !== value &&
                void attempt(run("bringing.set_decision", { provider: value }))
              }
              className="flex min-h-[52px] w-full items-center gap-4 px-5 py-3 text-left disabled:opacity-60"
            >
              <span className="flex min-w-[180px] flex-1 flex-col gap-0.5">
                <b className="text-body font-medium text-ink">{name}</b>
                <span className="text-faint text-ink-3">{line}</span>
              </span>
              {decision.provider === value && <Icon name="check" size="s" />}
            </button>
          </li>
        ))}
      </ul>
    </Group>
  );
}

export function WebhooksGroup({
  webhooks,
  locked,
  run,
}: {
  webhooks: BringingWebhooks;
  locked: boolean;
  run: Change;
}) {
  if (webhooks.hosted) return null;
  return (
    <Group anchor="bringing-webhooks" title="Real-time webhooks" sub={webhookSummary(webhooks)}>
      <WebhooksForm
        key={JSON.stringify([
          webhooks.mode,
          webhooks.public_url,
          webhooks.relay_url,
          webhooks.relay_token_set,
        ])}
        webhooks={webhooks}
        locked={locked}
        run={run}
      />
    </Group>
  );
}

function WebhooksForm({
  webhooks,
  locked,
  run,
}: {
  webhooks: BringingWebhooks;
  locked: boolean;
  run: Change;
}) {
  const [mode, setMode] = useState<WebhookMode>(webhooks.mode);
  const [publicUrl, setPublicUrl] = useState(webhooks.public_url ?? "");
  const [relayUrl, setRelayUrl] = useState(webhooks.relay_url ?? "");
  const [relayToken, setRelayToken] = useState("");
  const showRelay = mode === "auto" || mode === "relay";
  const showDirect = mode === "auto" || mode === "direct";

  async function save(event: FormEvent) {
    event.preventDefault();
    const done = await attempt(
      run("bringing.set_webhooks", {
        mode,
        public_url: publicUrl.trim() || null,
        relay_url: relayUrl.trim() || null,
        relay_token: relayToken.trim() || null,
        clear_relay_token: false,
      }),
    );
    if (done.ok) setRelayToken("");
  }

  async function clearToken() {
    const done = await attempt(
      run("bringing.set_webhooks", {
        mode,
        public_url: publicUrl.trim() || null,
        relay_url: relayUrl.trim() || null,
        relay_token: null,
        clear_relay_token: true,
      }),
    );
    if (done.ok) setRelayToken("");
  }

  return (
    <form onSubmit={(event) => void save(event)} className="flex flex-col gap-2">
      <ul className={ROWS}>
        <Row
          title="Delivery mode"
          sub="Push events arrive right away instead of waiting for a poll."
        >
          <select
            aria-label="Webhook delivery mode"
            className={FIELD}
            value={mode}
            disabled={locked}
            onChange={(event) => {
              const next = WEBHOOK_MODES.find(([value]) => value === event.target.value)?.[0];
              if (next) setMode(next);
            }}
          >
            {WEBHOOK_MODES.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </Row>
        {showRelay && (
          <Row
            title="Relay address"
            sub="WebSocket endpoint for real-time webhooks behind home Wi-Fi."
          >
            <input
              type="text"
              aria-label="Relay address"
              placeholder="wss://relay.example.com/ws/relay"
              className={FIELD}
              value={relayUrl}
              disabled={locked}
              onChange={(event) => setRelayUrl(event.target.value)}
            />
          </Row>
        )}
        {showRelay && (
          <Row
            title="Relay token"
            sub={
              webhooks.relay_token_set
                ? "Sealed with your Vault key."
                : "Bearer token for your webhook relay."
            }
          >
            <div className="flex flex-wrap items-center justify-end gap-2">
              <input
                type="password"
                aria-label="Relay token"
                placeholder={
                  webhooks.relay_token_set ? "Saved (leave blank to keep)" : "Paste token"
                }
                className={FIELD}
                value={relayToken}
                disabled={locked}
                onChange={(event) => setRelayToken(event.target.value)}
              />
              {webhooks.relay_token_set && (
                <Button
                  type="button"
                  variant="quiet"
                  size="sm"
                  disabled={locked}
                  onClick={() => void clearToken()}
                >
                  Clear token
                </Button>
              )}
            </div>
          </Row>
        )}
        {showDirect && (
          <Row
            title="Public HTTPS address"
            sub="Your server's public origin when running directly on the internet."
          >
            <input
              type="text"
              aria-label="Public HTTPS address"
              placeholder="https://atlas.example.com"
              className={FIELD}
              value={publicUrl}
              disabled={locked}
              onChange={(event) => setPublicUrl(event.target.value)}
            />
          </Row>
        )}
        <Row title="Save webhook settings">
          <Button type="submit" variant="primary" size="sm" disabled={locked}>
            Save webhooks
          </Button>
        </Row>
      </ul>
      {webhooks.restart_needed && (
        <p className={NOTE}>Restart Atlas for webhook routing changes to take effect.</p>
      )}
    </form>
  );
}
