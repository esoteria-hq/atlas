// A provider's card in Settings, as Speech lists its local models and cloud services and Search its
// providers, Language its plans, keys and own model: the name, what it costs (Free, Your key, or
// Your plan), where what the user gives it goes (On
// this computer, or Sent to the provider), and the key its state calls for: Download with its size,
// the download's progress with Cancel, a failure's sentence with Retry, why it can't run here, Set
// up for a cloud service with no key, Use once it can be used, and a check with In use on the
// chosen one. A keyed cloud service offers Test and Remove key, an installed local model Delete;
// neither on the one in use. A page that can change a provider's model or key offers Change beside
// Use and on the one in use, and a sentence to act on shows under the card. Props and callbacks
// only: the page maps its engine's data onto them.
import { type ReactNode, useId, useState } from "react";
import { Icon } from "../../components/icon";
import { Chip } from "../../components/ui/chip";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { Commands, notSaved, ROWS } from "./settings-parts";

/** What the provider costs the user: nothing, their own account's bill, or a plan they already
 * pay for. */
export type ProviderCost = "free" | "your-key" | "your-plan";

const COST_WORDS: Record<ProviderCost, string> = {
  free: "Free",
  "your-key": "Your key",
  "your-plan": "Your plan",
};

/** Where what the user gives it goes: it stays on this computer, or it is sent to a company. */
export type ProviderWhere = { kind: "this-computer" } | { kind: "sent"; to: string };

/** Where a cloud service's key came from: pasted in Settings, or set where Atlas runs, which only
 * there can take it away. */
export type KeyFrom = "key_file" | "environment";

export type ProviderState =
  | { kind: "download"; bytes: number }
  | { kind: "downloading"; received: number; total: number }
  | { kind: "failed"; said: string }
  | { kind: "unsupported"; said: string }
  | { kind: "setup" }
  | { kind: "ready"; keyFrom?: KeyFrom }
  | { kind: "chosen"; keyFrom?: KeyFrom };

/** What a provider said of a key: whether it works, in a sentence for the user. */
export interface KeyCheck {
  works: boolean;
  said: string;
}

export interface ProviderCardProps {
  /** "Parakeet v2", "OpenAI". */
  name: string;
  /** The model, or what a local one hears: "gpt-4o-transcribe", "English". */
  detail: string;
  cost: ProviderCost;
  where: ProviderWhere;
  state: ProviderState;
  selectionNote?: string;
  /** A call for this card is running: its keys wait. */
  busy?: boolean;
  /** Download, and Retry after a failed one. */
  onDownload?: () => void;
  onCancel?: () => void;
  onUse?: () => void;
  /** Set up: the page opens the provider's key sheet. */
  onSetup?: () => void;
  onTest?: () => Promise<KeyCheck>;
  /** Remove key on a cloud service, Delete on a local model. */
  onRemove?: () => void;
  /** Change, beside Use and on the chosen one: the page opens the provider's sheet again (another
   * model, another key). */
  onChange?: () => void;
  /** A sentence to act on, under the card: a key refused, a plan's program signed out. */
  problem?: string;
}

/** "714 MB", "1.4 GB", in the thousands a Mac's Finder counts in. */
export function sizeWords(bytes: number): string {
  if (bytes >= 1e9) return `${(bytes / 1e9).toFixed(1)} GB`;
  return `${Math.round(bytes / 1e6)} MB`;
}

/** The box of provider cards, a hairline between them. */
export function ProviderList({ label, children }: { label?: string; children: ReactNode }) {
  return (
    <ul aria-label={label} className={ROWS}>
      {children}
    </ul>
  );
}

export function ProviderCard(props: ProviderCardProps) {
  const { name, detail, cost, where, state, selectionNote, busy = false } = props;
  const nameId = useId();
  const selectionId = `${nameId}-selection`;
  const [testing, setTesting] = useState(false);
  const [tested, setTested] = useState<string | null>(null);
  const test = async () => {
    if (!props.onTest) return;
    setTesting(true);
    setTested(null);
    const checked = await attempt(props.onTest());
    setTested(
      checked.ok
        ? checked.value.said
        : notSaved(checked.error, { otherwise: "Atlas couldn't test the key. Try again." }),
    );
    setTesting(false);
  };
  const waits = busy || testing;
  const keyFrom = (state.kind === "ready" || state.kind === "chosen") && state.keyFrom;
  const said = (state.kind === "failed" || state.kind === "unsupported") && state.said;
  return (
    <li
      aria-labelledby={selectionNote ? `${nameId} ${selectionId}` : nameId}
      aria-current={state.kind === "chosen" ? "true" : undefined}
      className="flex min-h-[60px] flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3"
    >
      <span className="grid size-9 flex-none place-items-center rounded-inset bg-paper-3 text-ink-2">
        <Icon name={where.kind === "this-computer" ? "computer" : "globe"} />
      </span>
      <span className="flex min-w-[180px] flex-1 flex-col gap-0.5">
        <span className="flex flex-wrap items-center gap-2">
          <b id={nameId} className="text-body font-medium text-ink">
            {name}
          </b>
          <Chip>{COST_WORDS[cost]}</Chip>
        </span>
        <span className="text-faint text-ink-3">
          {[
            detail,
            where.kind === "this-computer" ? "On this computer" : `Sent to ${where.to}`,
            keyFrom === "environment" && "Key set outside Settings",
          ]
            .filter(Boolean)
            .join(" · ")}
          {selectionNote && (
            <>
              {" · "}
              <span id={selectionId}>{selectionNote}</span>
            </>
          )}
        </span>
        {said && <span className="text-faint text-ink-2">{said}</span>}
        {props.problem && (
          <span role="alert" className="text-faint text-ink-2">
            <Commands words={props.problem} />
          </span>
        )}
        {tested && (
          <output className="text-faint text-ink-2">
            <Commands words={tested} />
          </output>
        )}
      </span>
      <span className="flex flex-wrap items-center gap-2">
        <Keys {...props} busy={waits} test={() => void test()} testing={testing} />
      </span>
    </li>
  );
}

/** The keys the card's state calls for, at its right end. */
function Keys({
  name,
  cost,
  where,
  state,
  busy,
  onDownload,
  onCancel,
  onUse,
  onSetup,
  onTest,
  onRemove,
  onChange,
  test,
  testing,
}: ProviderCardProps & { busy: boolean; test: () => void; testing: boolean }) {
  const cloud = where.kind === "sent";
  const changeKey = onChange && (
    <Button
      size="sm"
      variant="quiet"
      aria-label={`Change ${name}`}
      disabled={busy}
      onClick={onChange}
    >
      Change
    </Button>
  );
  const testKey = onTest && (
    <Button
      size="sm"
      variant="quiet"
      aria-label={cost === "your-key" ? `Test ${name} key` : `Test ${name}`}
      disabled={busy}
      onClick={test}
    >
      {testing ? "Testing…" : "Test"}
    </Button>
  );
  switch (state.kind) {
    case "download":
      return (
        <>
          <span className="text-meta whitespace-nowrap text-ink-3 tabular-nums">
            {sizeWords(state.bytes)}
          </span>
          <Button
            size="sm"
            variant="quiet"
            aria-label={`Download ${name}`}
            disabled={busy}
            onClick={onDownload}
          >
            <Icon name="download" size="s" />
            Download
          </Button>
        </>
      );
    case "downloading":
      return (
        <DownloadProgress
          name={name}
          received={state.received}
          total={state.total}
          busy={busy}
          onCancel={onCancel}
        />
      );
    case "failed":
      return (
        <Button
          size="sm"
          variant="quiet"
          aria-label={`Retry downloading ${name}`}
          disabled={busy}
          onClick={onDownload}
        >
          Retry
        </Button>
      );
    case "unsupported":
      return null;
    case "setup":
      return (
        <Button
          size="sm"
          variant="quiet"
          aria-label={`Set up ${name}`}
          disabled={busy}
          onClick={onSetup}
        >
          Set up
        </Button>
      );
    case "ready":
      return (
        <>
          <Button
            size="sm"
            variant="primary"
            aria-label={`Use ${name}`}
            disabled={busy}
            onClick={onUse}
          >
            Use
          </Button>
          {testKey}
          {changeKey}
          {onRemove && state.keyFrom !== "environment" && (
            <Button
              size="sm"
              variant="ghost"
              aria-label={cloud ? `Remove ${name} key` : `Delete ${name}`}
              disabled={busy}
              onClick={onRemove}
            >
              {cloud ? "Remove key" : "Delete"}
            </Button>
          )}
        </>
      );
    case "chosen":
      return (
        <>
          {testKey}
          {changeKey}
          <span className="flex items-center gap-1.5 text-meta font-medium text-ink">
            <Icon name="check" size="s" />
            In use
          </span>
        </>
      );
    default: {
      const _exhaustive: never = state;
      return _exhaustive;
    }
  }
}

/** A download under way: a thin bar, "312 MB of 714 MB", and Cancel. */
export function DownloadProgress({
  name,
  received,
  total,
  busy = false,
  onCancel,
}: {
  /** The model downloading, which names the bar and its Cancel. */
  name: string;
  received: number;
  total: number;
  busy?: boolean;
  onCancel?: () => void;
}) {
  const share = total > 0 ? Math.min(100, Math.round((received / total) * 100)) : 0;
  const words = `${sizeWords(received)} of ${sizeWords(total)}`;
  return (
    <span className="flex items-center gap-3">
      <span className="flex w-[160px] flex-col gap-1">
        <span
          role="progressbar"
          aria-label={`Downloading ${name}`}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={share}
          aria-valuetext={words}
          className="block h-1 overflow-hidden rounded-full bg-paper-3"
        >
          <i
            className="block h-full rounded-full bg-work transition-[width] duration-300 motion-reduce:transition-none"
            style={{ width: `${share}%` }}
          />
        </span>
        <span className="text-faint text-ink-3 tabular-nums">{words}</span>
      </span>
      <Button
        size="sm"
        variant="ghost"
        aria-label={`Cancel downloading ${name}`}
        disabled={busy}
        onClick={onCancel}
      >
        Cancel
      </Button>
    </span>
  );
}
