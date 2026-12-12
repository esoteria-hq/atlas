// Caution badge, one-line note, and confirmation callout for connecting a consumer Claude
// subscription in a third-party app (Choose your AI onboarding and Settings › Models).
import type { ReactNode } from "react";

const CLAUDE_RISK_SHORT = "Anthropic restricts third-party apps from using Claude subscriptions.";
const CLAUDE_RISK_DETAIL =
  "Anthropic's terms restrict using consumer Pro and Max logins in third-party apps and may throttle or suspend your account. For full compliance, use an Anthropic API key instead.";

export function ClaudeRiskBadge() {
  return (
    <span className="inline-flex items-center rounded-full border border-warn/40 bg-warn-soft px-2 py-0.5 text-faint font-medium text-warn">
      Use at your own risk
    </span>
  );
}

export function ClaudeRiskNote() {
  return <span className="text-faint text-warn">{CLAUDE_RISK_SHORT}</span>;
}

export function ClaudeRiskNotice({ children }: { children?: ReactNode }) {
  return (
    <div
      role="note"
      aria-label="Claude subscription risk"
      className="flex flex-col gap-2.5 rounded-paper border border-warn/40 bg-warn-soft px-3 py-2.5 text-faint text-warn"
    >
      <p className="m-0 leading-relaxed">
        <strong className="font-semibold">Use your Claude subscription at your own risk.</strong>{" "}
        {CLAUDE_RISK_DETAIL}
      </p>
      {children}
    </div>
  );
}
