// A card that spends money or credits (`ApprovalCard.charge`): what it pays, the shop, the exact
// amount and the payment method, as the engine's passkey challenge names them, and beside a
// website Pay button's amount the page's total when it says another (shown, never signed); and,
// when its Approve found no passkey on this computer, the offer to add one, after which it
// approves again and Touch ID asks (.scratch/approvals-auto-review/issues/11-purchases-need-a-passkey.md).
import { use, useState } from "react";
import type { CardCharge } from "../../../contract/generated";
import { EngineContext } from "../../api/engine-context";
import { CardProblem } from "../../components/card-frame";
import { Button } from "../../components/ui/button";
import { addPasskey, NONE_YET, windowPasskeys } from "../../store/card-passkeys";
import { Lines } from "./card-parts";

export function ChargeShown({ charge }: { charge: CardCharge }) {
  // A cancel pays nothing, and a Pay of no amount Atlas could read can't go (its card offers no
  // yes, `refused` saying why): neither has an amount or a way to pay but "Not known".
  if (charge.cancels || charge.refused)
    return (
      <div className="flex flex-col gap-1">
        <Lines lines={[["Shop", charge.shop]]} />
        {charge.refused && <p className="m-0 text-ink-2">{charge.refused}</p>}
      </div>
    );
  return (
    <Lines
      lines={[
        ["Shop", charge.shop],
        ["Amount", charge.amount],
        ["Page total", charge.total],
        ["Pay with", charge.method],
      ]}
    />
  );
}

/** Adding this computer's passkey: ready to press (with why the last press didn't add one), or
 * under way. */
type Adding = { kind: "ready"; problem: string | null } | { kind: "adding" };

/** "No passkeys yet": Add passkey makes and registers this computer's, then `onAdded` approves
 * again. */
export function AddPasskeyBar({ onAdded }: { onAdded: () => void }) {
  const engine = use(EngineContext);
  const [adding, setAdding] = useState<Adding>({ kind: "ready", problem: null });
  const add = async () => {
    if (!engine) return;
    setAdding({ kind: "adding" });
    const refused = await addPasskey(engine, windowPasskeys());
    setAdding({ kind: "ready", problem: refused });
    if (!refused) onAdded();
  };
  const problem = adding.kind === "ready" ? adding.problem : null;
  return (
    <div className="flex flex-col gap-2 border-t border-hair-2 pt-3">
      <div className="flex items-center justify-between gap-3">
        <span role="status" className="text-meta text-ink-2">
          {NONE_YET}
        </span>
        <Button
          size="sm"
          variant="primary"
          disabled={adding.kind === "adding" || !engine}
          onClick={add}
        >
          Add passkey
        </Button>
      </div>
      {problem && <CardProblem>{problem}</CardProblem>}
    </div>
  );
}
