// First discovery on Home past the line under the greeting: only a mailbox Atlas couldn't read
// whole, while that keeps the check from finishing (the rep decided 2026-10-20 that its coverage
// notes, "Looking at the 30 days before you connected email…", stay off Home).
import type { DiscoveryStatus } from "../../../contract/generated";

export function DiscoveryProgress({ state }: { state: DiscoveryStatus | undefined }) {
  if (!state || !["partial", "retry", "paused"].includes(state.state)) return null;
  const accounts = state.accounts ?? [];
  if (!accounts.some((account) => account.problem)) return null;
  return (
    <div aria-label="First useful discovery" className="text-meta text-ink-3">
      {accounts
        .filter((account) => account.problem)
        .map((account) => (
          <p key={account.connection_id}>
            {account.address ? `${account.address}: ` : ""}
            {account.problem}
          </p>
        ))}
    </div>
  );
}
