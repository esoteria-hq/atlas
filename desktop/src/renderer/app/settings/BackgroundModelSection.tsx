// Settings › Language › Background work: optional dedicated model for routines, wake-ups, hourly
// rounds, and memory upkeep while keeping the user's main model or subscription for chat.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import type {
  ModelKeySaveParams,
  ModelKeyView,
  ModelProviderName,
  ModelProviderView,
} from "../../../contract/generated";
import { reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import {
  localServersQuery,
  MODEL_KEY,
  type ModelsAsked,
  modelListQuery,
} from "../../api/model-key";
import { dayOf } from "../../api/plan";
import { useEngineComputer } from "../../api/self-hosted";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useTimer } from "../../lib/timers";
import { useOffline } from "../../store/reach";
import { type ChosenModel, choicesOf, ModelChoice } from "./ModelChoice";
import { FIELD, Group, Row, ROWS } from "./settings-parts";

const LEAST_KEY = 8;
const MODEL_SERVER = "model-server" satisfies ModelProviderName;
const isModelServer = (provider: Pick<ModelProviderView, "name">): boolean =>
  provider.name === MODEL_SERVER;
const typedAddress = (kept: string): string => kept.replace(/\/v1\/?$/, "");

export function BackgroundModelSection({ shown }: { shown: ModelKeyView }) {
  const engine = useEngine();
  const computer = useEngineComputer();
  const queries = useQueryClient();
  const offline = useOffline();
  const bg = shown.background ?? null;
  const [editing, setEditing] = useState(false);
  const [removing, setRemoving] = useState(false);
  const bgProvider = shown.providers.find((each) => each.name === bg?.provider);
  const remove = async () => {
    setRemoving(true);
    const removed = await attempt(engine.once("model_key.remove_background", {}));
    if (removed.ok) {
      queries.setQueryData(MODEL_KEY, removed.value);
      toast("Background work now uses your main model.");
    } else toast(reason(removed.error));
    setRemoving(false);
  };
  return (
    <Group title="Background work">
      <ul className={ROWS}>
        <Row
          title={
            bg ? `${bgProvider?.shown ?? bg.provider} · ${bg.model}` : "Same as your main model"
          }
          sub={
            bg
              ? bg.refused
                ? bg.refused
                : `Routines, wake-ups, hourly rounds, and memory upkeep run on this model${bg.address ? ` at ${typedAddress(bg.address)}` : ""}. Saved ${dayOf(bg.saved_at)}.`
              : "Optional: route routines, hourly rounds, and memory upkeep to a cheaper API model or a local Ollama/LM Studio model while keeping your main model for chat."
          }
        >
          <div className="flex items-center gap-2">
            {bg && (
              <Button
                size="sm"
                variant="quiet"
                disabled={removing || offline}
                onClick={() => void remove()}
              >
                Remove
              </Button>
            )}
            <Button
              size="sm"
              variant="quiet"
              disabled={removing || offline}
              onClick={() => setEditing((open) => !open)}
            >
              {editing ? "Close" : bg ? "Change" : "Choose model"}
            </Button>
          </div>
        </Row>
      </ul>
      {editing && (
        <BackgroundKeyForm shown={shown} computer={computer} onSaved={() => setEditing(false)} />
      )}
    </Group>
  );
}

function BackgroundKeyForm({
  shown,
  computer,
  onSaved,
}: {
  shown: ModelKeyView;
  computer: string;
  onSaved: () => void;
}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const offline = useOffline();
  const bg = shown.background ?? null;
  const first = shown.providers.find((each) => each.name === bg?.provider) ?? shown.providers[0];
  const [name, setName] = useState<ModelProviderName | undefined>(first?.name);
  const chosen: ModelProviderView | undefined = shown.providers.find((each) => each.name === name);
  const [model, setModel] = useState<ChosenModel>({
    from: "choice",
    name: bg?.provider === name && bg?.model ? bg.model : (chosen?.models[0] ?? ""),
  });
  const [address, setAddress] = useState(
    bg?.provider === MODEL_SERVER && bg.address ? typedAddress(bg.address) : "",
  );
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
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
  const localServers =
    useQuery({
      ...localServersQuery(engine),
      enabled: server && shown.plan === null,
    }).data?.servers ?? [];
  const list = useQuery({
    ...modelListQuery({ engine, provider: chosen?.name ?? "openai", asked, server }),
    enabled: chosen !== undefined && (!server || asked.address !== ""),
  });
  if (!chosen) return null;
  const keepsKey =
    bg?.provider === chosen.name &&
    (!server || address.trim() === typedAddress(bg.address ?? "")) &&
    !key.trim();
  const pick = (picked: string) => {
    const next = shown.providers.find((each) => each.name === picked);
    if (!next) return;
    setName(next.name);
    setModel({
      from: "choice",
      name: bg?.provider === next.name && bg.model ? bg.model : (next.models[0] ?? ""),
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
    const params: ModelKeySaveParams = {
      provider: chosen.name,
      model: model.name.trim(),
      key: keepsKey ? null : key,
    };
    const saved = await attempt(
      engine.once(
        "model_key.save_background",
        server ? { ...params, address: address.trim() } : params,
      ),
    );
    if (saved.ok) {
      queries.setQueryData(MODEL_KEY, saved.value);
      setKey("");
      toast(`Background work now runs on ${chosen.shown} · ${params.model}.`);
      onSaved();
    } else setProblem(reason(saved.error));
    setBusy(false);
  };
  return (
    <form
      aria-label="Background work model"
      autoComplete="off"
      className="mt-2"
      onSubmit={(event) => void save(event)}
    >
      <ul className={ROWS}>
        <Row title="Provider">
          <select
            aria-label="Background provider"
            className={FIELD}
            value={chosen.name}
            disabled={busy}
            onChange={(event) => pick(event.target.value)}
          >
            {shown.providers.map((each) => (
              <option key={each.name} value={each.name}>
                {isModelServer(each) ? "My own model" : each.shown}
              </option>
            ))}
          </select>
        </Row>
        {server && (
          <Row
            title="Address"
            sub={
              <>
                {`Where your model server answers on ${computer} or your network.`}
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
                          ? `Use ${found.name} (${found.models.length})`
                          : `Use ${found.name}`}
                      </Button>
                    ))}
                  </span>
                )}
              </>
            }
          >
            <input
              aria-label="Background address"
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
        <Row title="Model">
          <ModelChoice
            choices={choicesOf(chosen, list.data)}
            chosen={model}
            disabled={busy}
            onChoose={setModel}
          />
        </Row>
        <Row title={server ? "Key" : `${chosen.shown} key`}>
          <input
            aria-label={server ? "Background key" : `Background ${chosen.shown} key`}
            className={FIELD}
            type="password"
            autoComplete="off"
            spellCheck={false}
            value={key}
            disabled={busy}
            placeholder={bg?.provider === chosen.name ? "Leave empty to keep saved key" : ""}
            onChange={(event) => {
              setKey(event.target.value);
              askSoon({ key: event.target.value, address });
            }}
          />
        </Row>
      </ul>
      <div className="mt-2 flex flex-wrap items-center justify-end gap-3 px-1">
        {problem && (
          <p role="alert" className="m-0 mr-auto text-meta text-ink-2">
            {problem}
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
          {busy ? "Checking…" : "Save background model"}
        </Button>
      </div>
    </form>
  );
}
