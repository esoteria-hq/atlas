// A card that spends money or credits (`ApprovalCard.charge`): what it pays, where, how much, how.
import { use, useState } from "react";
import type { CardCharge } from "../../../contract/generated";
import { EngineContext } from "../../api/engine-context";
import { CardProblem } from "../../components/card-frame";
import { Button } from "../../components/ui/button";
import { addPasskey, NONE_YET, windowPasskeys } from "../../store/card-passkeys";
import { Lines } from "./card-parts";

export function ChargeShown({ charge }: { charge: CardCharge }) {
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

type Adding = { kind: "ready"; problem: string | null } | { kind: "adding" };

/** Add passkey registers this computer's passkey, then calls `onAdded` to approve again. */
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
