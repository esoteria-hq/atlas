// The spending limit and Stop everything behind the renderer's typed engine boundary (`safety.*`).
import type { RpcMethods, SafetyState } from "../../src/contract/generated";

type Method =
  "safety.read" | "safety.emergency_stop" | "safety.emergency_resume" | "safety.set_spend_caps";

type Handlers = {
  [M in Method]: (
    params: RpcMethods[M]["params"],
    exchange: {
      answer(result: RpcMethods[M]["result"]): void;
      refuse(error: { code: number; message: string }): void;
    },
  ) => void;
};

export class FakeSafety {
  state: SafetyState = {
    active: false,
    reason: "",
    engaged_at: null,
    engaged_by: "",
    released_at: null,
    hourly_spent_usd: 0,
    hourly_cap_usd: null,
    daily_spent_usd: 0,
    daily_cap_usd: null,
  };
  refusal: string | null = null;
  stoppedTasks = 0;
  stoppedLiveRuns = 0;

  readonly handlers: Handlers = {
    "safety.read": (_params, { answer, refuse }) => {
      if (this.refusal) return refuse({ code: -32000, message: this.refusal });
      answer({ ...this.state });
    },
    "safety.emergency_stop": ({ reason = "" }, { answer, refuse }) => {
      if (this.refusal) return refuse({ code: -32000, message: this.refusal });
      this.state = {
        ...this.state,
        active: true,
        reason,
        engaged_at: 1_700_000_000,
        engaged_by: "desktop",
        released_at: null,
      };
      answer({
        ...this.state,
        stopped_tasks: this.stoppedTasks,
        stopped_live_runs: this.stoppedLiveRuns,
      });
    },
    "safety.emergency_resume": (_params, { answer, refuse }) => {
      if (this.refusal) return refuse({ code: -32000, message: this.refusal });
      this.state = {
        ...this.state,
        active: false,
        released_at: 1_700_000_100,
      };
      answer({ ...this.state });
    },
    "safety.set_spend_caps": (
      { hourly_cap_usd = null, daily_cap_usd = null },
      { answer, refuse },
    ) => {
      if (this.refusal) return refuse({ code: -32000, message: this.refusal });
      this.state = {
        ...this.state,
        hourly_cap_usd,
        daily_cap_usd,
      };
      answer({ ...this.state });
    },
  };
}
