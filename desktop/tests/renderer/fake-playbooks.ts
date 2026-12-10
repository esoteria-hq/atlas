// Adoptable Playbooks behind the renderer's typed engine boundary.
import type { RpcMethods } from "../../src/contract/generated";

type Method =
  | "playbook.list"
  | "playbook.inspect"
  | "playbook.adopt"
  | "playbook.configure"
  | "playbook.status";

type Handlers = {
  [M in Method]: (
    params: RpcMethods[M]["params"],
    exchange: {
      answer(result: RpcMethods[M]["result"]): void;
      refuse(error: { code: number; message: string }): void;
    },
  ) => void;
};

export const playbookHandlers: Handlers = {
  "playbook.list": (_params, { answer }) => answer({ playbooks: [] }),
  "playbook.inspect": (_params, { refuse }) =>
    refuse({ code: -32602, message: "Playbook not found." }),
  "playbook.adopt": (
    { playbook_id, name, schedule, preferences = {}, state = {}, activate },
    { answer },
  ) =>
    answer({
      playbook_id,
      routine_id: `routine-${playbook_id}`,
      name: name ?? playbook_id,
      schedule: schedule ?? null,
      enabled: activate ?? false,
      version: "1",
      preferences,
      state,
      getting_started: "",
    }),
  "playbook.configure": ({ routine_id, preferences, state }, { answer }) =>
    answer({
      playbook_id: routine_id,
      routine_id,
      preferences: preferences ?? {},
      state: state ?? {},
      updated_at: 0,
    }),
  "playbook.status": (_params, { answer }) =>
    answer({ adoptions: [], runs_last_hour: 0, max_runs_per_hour: 30 }),
};
