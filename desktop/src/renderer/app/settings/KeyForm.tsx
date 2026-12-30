// The key form of a first launch's Which AI (`ChooseAi`): the provider, the model the user chooses
// from those the provider serves that key (`ModelChoice`), and the key, masked, each a row of its
// box, Save under it; for the user's own model server (Ollama, LM Studio, llama.cpp, vLLM), its
// address first and the key only if it asks for one. A key is checked before it is kept and never
// comes back. A key typed stays in its box until Save keeps it, and goes when the provider changes.
// Changing only the model leaves the key box empty to keep the saved key, which the engine checks
// again (a server's only at the same address). Settings › Language lists the same providers as
// cards, each with its own sheet (`LanguageTab`).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import type {
  ModelKeySaveParams,
  ModelKeyView,
  ModelProviderName,
  ModelProviderView,
  ReasoningEffort,
} from "../../../contract/generated";
import { AlreadyDone, reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import {
  localServersQuery,
  MODEL_KEY,
  type ModelsAsked,
  modelListQuery,
} from "../../api/model-key";
import { useEngineComputer } from "../../api/self-hosted";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Select } from "../../components/ui/select";
import { attempt } from "../../lib/attempt";
import { useTimer } from "../../lib/timers";
import { useOffline } from "../../store/reach";
import { type ChosenModel, choicesOf, ModelChoice, modelWords } from "./ModelChoice";
import { Commands, FIELD, Group, Row, ROWS, Segmented } from "./settings-parts";

const EFFORT_OPTIONS: readonly { value: ReasoningEffort; label: string }[] = [
  { value: "low", label: "Low" },
  { value: "medium", label: "Medium" },
  { value: "high", label: "High" },
  { value: "max", label: "Max" },
];

/** The fewest characters of a key the engine takes (`store.model_keys.LEAST_KEY`): a shorter one
 * typed so far lists nothing with it. */
export const LEAST_KEY = 8;

/** The provider that is the user's own model server, which they run themselves. */
const MODEL_SERVER = "model-server" satisfies ModelProviderName;

/** Whether `provider` is the user's own model server rather than a company they bring a key to. */
export const isModelServer = (provider: Pick<ModelProviderView, "name">): boolean =>
  provider.name === MODEL_SERVER;

/** The address the user typed, as the engine kept it with `/v1` after it. */
export const typedAddress = (kept: string): string => kept.replace(/\/v1\/?$/, "");

/** The provider, the model (its suggestions offered, any other typed), and the key, masked: each
 * a row of the group's box, Save under it; for the user's own model server, its address first and
 * the key only if it asks for one. A first launch's Which AI shows it too, opened on `provider`. */
export function KeyForm({
  shown,
  provider,
}: {
  shown: ModelKeyView;
  provider?: ModelProviderName | undefined;
}) {
  const engine = useEngine();
  const computer = useEngineComputer();
  const queries = useQueryClient();
  const offline = useOffline();
  const first =
    shown.providers.find((each) => each.name === (provider ?? shown.provider)) ??
    shown.providers[0];
  const [name, setName] = useState<ModelProviderName | undefined>(first?.name);
  const chosen: ModelProviderView | undefined = shown.providers.find((each) => each.name === name);
  const [model, setModel] = useState<ChosenModel>({
    from: "choice",
    name: shown.provider === name && shown.model ? shown.model : (chosen?.models[0] ?? ""),
  });
  const [address, setAddress] = useState(
    shown.provider === MODEL_SERVER && shown.address ? typedAddress(shown.address) : "",
  );
  const [key, setKey] = useState("");
  const [effort, setEffort] = useState<ReasoningEffort>(shown.effort ?? "medium");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  // The model list is asked again a moment after the key or the address stops changing, so each
  // keystroke doesn't reach the provider.
  const [asked, setAsked] = useState<ModelsAsked>({ key: "", address, asked: 0 });
  const settle = useTimer();
  const ask = (next: { key: string; address: string }) =>
    setAsked((before) => ({
      key: next.key.trim().length >= LEAST_KEY ? next.key.trim() : "",
      address: next.address.trim(),
      asked: before.asked + 1,
    }));
  const askSoon = (next: { key: string; address: string }) => settle.start(600, () => ask(next));
  const server = chosen !== undefined && isModelServer(chosen);
  const detected = useQuery({
    ...localServersQuery(engine),
    enabled: server && shown.plan === null,
  });
  const localServers = detected.data?.servers ?? [];
  const list = useQuery({
    ...modelListQuery({ engine, provider: chosen?.name ?? "openai", asked, server }),
    enabled: chosen !== undefined && (!server || asked.address !== ""),
  });
  if (!chosen) return null;
  // An empty key box keeps the key saved for this provider (a server's only at its address), so
  // changing the model alone needs no key pasted again; the engine checks it again.
  const keepsKey =
    shown.provider === chosen.name &&
    (!server || address.trim() === typedAddress(shown.address ?? "")) &&
    !key.trim();
  // A key is typed for one provider: choosing another empties it, and its list is read with no
  // key typed, so the key never goes to another provider.
  const pick = (picked: string) => {
    const next = shown.providers.find((each) => each.name === picked);
    if (!next) return;
    setName(next.name);
    setModel({
      from: "choice",
      name: shown.provider === next.name && shown.model ? shown.model : (next.models[0] ?? ""),
    });
    setKey("");
    settle.cancel();
    ask({ key: "", address });
    setProblem(null);
  };
  const save = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setProblem(null);
    const asked: ModelKeySaveParams = {
      provider: chosen.name,
      model: model.name.trim(),
      key: keepsKey ? null : key,
    };
    const saved = await attempt(
      engine.once("model_key.save", server ? { ...asked, address: address.trim() } : asked),
    );
    if (saved.ok) {
      let next = saved.value instanceof AlreadyDone ? null : saved.value;
      if (!next || effort !== (next.effort ?? "medium")) {
        const applied = await attempt(engine.once("model_key.set_effort", { effort }));
        if (applied.ok && !(applied.value instanceof AlreadyDone)) next = applied.value;
      }
      if (next) queries.setQueryData(MODEL_KEY, next);
      else void queries.invalidateQueries({ queryKey: MODEL_KEY });
      // Emptied once kept: the key stays only while Save may be pressed again with it.
      setKey("");
      ask({ key: "", address });
      setModel({ from: "choice", name: asked.model });
      toast(
        server
          ? "Atlas now runs on your own model."
          : `Atlas now runs on your ${chosen.shown} key.`,
      );
    } else setProblem(reason(saved.error));
    setBusy(false);
  };
  return (
    <form aria-label="Your own key" autoComplete="off" onSubmit={(event) => void save(event)}>
      <Group title={shown.provider ? "Change your key" : "Your own key"} anchor="own-key">
        <ul className={ROWS}>
          <Row title="Provider">
            <Select
              className="w-[260px]"
              aria-label="Provider"
              value={chosen.name}
              disabled={busy}
              onChange={(event) => pick(event.target.value)}
            >
              {shown.providers.map((each) => (
                <option key={each.name} value={each.name}>
                  {isModelServer(each) ? "My own model" : each.shown}
                </option>
              ))}
            </Select>
          </Row>
          {server && (
            <Row
              title="Address"
              sub={
                <>
                  {`Where your model server answers: Ollama, LM Studio, llama.cpp or vLLM, on ${computer} or another on your network.`}
                  {localServers.length > 0 && (
                    <span className="mt-2 flex flex-wrap gap-1.5">
                      {localServers.map((found) => (
                        <Button
                          key={found.address}
                          type="button"
                          size="sm"
                          variant="quiet"
                          disabled={busy}
                          onClick={() => {
                            setAddress(found.address);
                            if (found.models[0]) {
                              setModel({ from: "choice", name: found.models[0] });
                            }
                            settle.cancel();
                            ask({ key, address: found.address });
                            setProblem(null);
                          }}
                        >
                          {found.models.length > 0
                            ? `Use ${found.name} · ${found.models.length}`
                            : `Use ${found.name}`}
                        </Button>
                      ))}
                    </span>
                  )}
                </>
              }
            >
              <input
                aria-label="Address"
                className={FIELD}
                type="text"
                value={address}
                disabled={busy}
                spellCheck={false}
                placeholder="http://localhost:11434"
                onChange={(event) => {
                  setAddress(event.target.value);
                  askSoon({ key, address: event.target.value });
                }}
              />
            </Row>
          )}
          <Row
            title="Model"
            sub={modelWords({
              chosen,
              server,
              list: list.data,
              keyed: key.trim().length >= LEAST_KEY || shown.provider === chosen.name,
            })}
          >
            <ModelChoice
              choices={choicesOf(chosen, list.data)}
              chosen={model}
              disabled={busy}
              onChoose={setModel}
            />
          </Row>
          <Row
            title={server ? "Key" : `${chosen.shown} key`}
            sub={
              server ? (
                "Only if your server asks for one."
              ) : (
                <>
                  {chosen.keys_page && `Make one at ${chosen.keys_page}`}
                  {chosen.free_tier && <span className="block">{chosen.free_tier}</span>}
                </>
              )
            }
          >
            <input
              aria-label={server ? "Key" : `${chosen.shown} key`}
              className={FIELD}
              type="password"
              autoComplete="off"
              spellCheck={false}
              value={key}
              disabled={busy}
              placeholder={
                shown.provider === chosen.name ? "Leave empty to keep your saved key" : ""
              }
              onChange={(event) => {
                setKey(event.target.value);
                askSoon({ key: event.target.value, address });
              }}
            />
          </Row>
          <Row title="Effort">
            <Segmented
              label="Reasoning effort"
              value={effort}
              options={EFFORT_OPTIONS}
              disabled={busy}
              onChange={setEffort}
            />
          </Row>
        </ul>
        <div className="flex flex-wrap items-center justify-end gap-3 px-1">
          {problem && (
            <p role="alert" className="m-0 mr-auto text-meta text-ink-2">
              <Commands words={problem} />
            </p>
          )}
          {busy && server && (
            <p className="m-0 mr-auto text-meta text-ink-3">
              A model on a computer without a graphics card can take a few minutes to answer.
            </p>
          )}
          <Button
            type="submit"
            size="sm"
            variant="primary"
            disabled={
              busy ||
              offline ||
              !model.name.trim() ||
              (server ? !address.trim() : !keepsKey && key.trim().length < LEAST_KEY)
            }
          >
            {busy
              ? server
                ? "Checking your model server…"
                : `Checking with ${chosen.shown}…`
              : "Save"}
          </Button>
        </div>
      </Group>
    </form>
  );
}
