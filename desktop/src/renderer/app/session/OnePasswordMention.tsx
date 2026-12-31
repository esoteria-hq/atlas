// Merge-safe @1Password composer mention helper: triggers on @ / @1 / @1p / @1password when
// connected or detected on this device, offers inline Connect when installed & disconnected, and
// inserts `@1Password ` at the caret cleanly without custom focus or key-capture side effects.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { NO_ONEPASSWORD_DETECTED } from "../../../shared/onepassword";
import { useEngine } from "../../api/engine-context";
import {
  connectOnePassword,
  DISCONNECTED_ONEPASSWORD_STATUS,
  useLocalOnePasswordDetection,
  useOnePasswordStatus,
} from "../../api/onepassword";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";

interface MentionRange {
  start: number;
  end: number;
}

export function matchOnePasswordMention(text: string, caret: number): MentionRange | null {
  const end = Math.max(0, Math.min(caret, text.length));
  const before = text.slice(0, end);
  const match = /(?:^|[\s(])(@([A-Za-z0-9_]*))$/.exec(before);
  if (!match) return null;
  const token = match[1] ?? "";
  const query = match[2] ?? "";
  if (!"1password".startsWith(query.toLowerCase())) return null;
  return { start: end - token.length, end };
}

function insertOnePasswordMention(
  text: string,
  range: MentionRange,
): { text: string; caret: number } {
  const after = text.slice(range.end);
  const inserted = after.startsWith(" ") ? "@1Password" : "@1Password ";
  return {
    text: `${text.slice(0, range.start)}${inserted}${after}`,
    caret: range.start + inserted.length,
  };
}

export function OnePasswordMention({
  text,
  caret,
  onInsert,
  className,
}: {
  text: string;
  caret: number | null;
  onInsert: (nextText: string, nextCaret: number) => void;
  className?: string;
}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const statusQuery = useOnePasswordStatus();
  const deviceQuery = useLocalOnePasswordDetection();
  const [connecting, setConnecting] = useState(false);

  const range = matchOnePasswordMention(text, caret ?? text.length);
  if (!range) return null;

  const status = statusQuery.data ?? DISCONNECTED_ONEPASSWORD_STATUS;
  const device = deviceQuery.data ?? NO_ONEPASSWORD_DETECTED;
  const detected = status.detected_on_device || device.detected;
  if (!status.connected && !detected) return null;

  const version = status.app_version ?? device.app_version;

  const handleConnect = async () => {
    setConnecting(true);
    const res = await attempt(
      connectOnePassword(engine, queries, {
        mode: "local_desktop_relay",
        ...(version ? { app_version: version } : {}),
      }),
    );
    if (!res.ok) toast("Atlas couldn't connect 1Password right now. Try again.");
    setConnecting(false);
  };

  return (
    <section
      aria-label="@1Password suggestion"
      className={cn(
        "mx-2.5 mt-2 flex items-center justify-between gap-2 rounded-[10px] border border-hair bg-paper px-3 py-2",
        className,
      )}
    >
      <button
        type="button"
        onClick={() => {
          const inserted = insertOnePasswordMention(text, range);
          onInsert(inserted.text, inserted.caret);
        }}
        className="flex min-w-0 flex-1 items-center gap-2.5 text-left text-ink transition-colors hover:text-ink-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
      >
        <span className="grid size-7 flex-none place-items-center rounded-[6px] bg-paper-2 text-ink-2">
          <Icon name="shield" size="s" />
        </span>
        <span className="min-w-0">
          <span className="block text-body font-medium text-ink">@1Password</span>
          <span className="block truncate text-faint text-ink-3">
            Use your 1Password logins without a shared vault
          </span>
        </span>
      </button>
      {!status.connected && detected && (
        <Button
          type="button"
          variant="quiet"
          size="sm"
          disabled={connecting}
          onClick={() => void handleConnect()}
        >
          Connect
        </Button>
      )}
    </section>
  );
}
