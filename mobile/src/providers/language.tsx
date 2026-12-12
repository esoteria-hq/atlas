import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type {
  ModelKeyView,
  ModelProviderView,
  ReasoningEffort,
  SubscriptionName,
  SignInFolder,
} from "../../../desktop/src/contract/generated";
import { Button, Card, Field, Label, Row, Section } from "../ui";
import { Filters, Load } from "../collections";
import { useAtlas } from "../runtime";
import { answerOf } from "../engine";
import { Choose, Remove, KeyLink, useSave, useSecret } from "./common";
import { activeModel, type Role } from "./status";

const roles = { main: "Main", helpers: "Helpers", background: "Background" };
const purposes = {
  main: "For chat, planning and work you give Atlas directly.",
  helpers: "For agents Atlas brings in to help with a task.",
  background: "For routines, scheduled checks and memory upkeep.",
};
const plans = { claude: "Claude", chatgpt: "ChatGPT" };
const efforts = ["low", "medium", "high", "max"] as const;
type Context = { view: ModelKeyView; role: Role };

export function Language() {
  const { engine, online } = useAtlas();
  const [role, set] = useState<Role>("main");
  const read = useQuery({
    queryKey: ["model", "language"],
    enabled: online,
    queryFn: () => engine.request("model_key.get", {}),
  });
  return (
    <>
      <Filters items={roles} current={role} onSelect={set} />
      <Load read={read} />
      {read.data && <Settings key={role} role={role} view={read.data} />}
    </>
  );
}

function Settings({ view, role }: Context) {
  const { engine } = useAtlas();
  const save = useSave();
  const [open, show] = useState("");
  const toggle = (id: string) => () => show(open === id ? "" : id);
  const saved =
    role === "background"
      ? view.background
      : role === "helpers"
        ? view.subagent?.mode === "provider"
          ? view.subagent
          : null
        : view;
  const remove =
    role === "background"
      ? "model_key.remove_background"
      : role === "helpers"
        ? "model_key.remove_subagent"
        : "model_key.remove";
  const canRemove =
    role === "helpers"
      ? view.subagent && view.subagent.mode !== "inherit"
      : saved?.provider;
  const subscriptions =
    role === "main"
      ? view.plan === null || view.subscription
        ? (["claude", "chatgpt"] as const)
        : []
      : role === "helpers" && view.subscription
        ? [view.subscription.name]
        : [];
  return (
    <>
      <Card>
        <Label strong size={18}>
          {activeModel(view, role)}
        </Label>
        <Label tone="muted" size={14}>
          {purposes[role]}
        </Label>
        {saved?.refused && <Label tone="error">{saved.refused}</Label>}
        {saved?.notes?.map((note) => (
          <Label key={note} tone="muted" size={14}>
            {note}
          </Label>
        ))}
        {role === "main" && (
          <>
            {view.subscription?.note && (
              <Label tone="muted">{view.subscription.note}</Label>
            )}
            <Choose
              label="Reasoning effort"
              options={efforts}
              value={view.effort}
              disabled={save.disabled}
              select={(effort) =>
                void save.run(async () =>
                  answerOf(
                    await engine.once("model_key.set_effort", { effort }),
                  ),
                )
              }
            />
            {view.subscription && !view.subscription.in_config && (
              <Remove
                title="Disconnect subscription"
                disabled={save.disabled}
                press={() =>
                  void save.run(async () =>
                    answerOf(
                      await engine.once("model_key.leave_subscription", {}),
                    ),
                  )
                }
              />
            )}
          </>
        )}
        {!!canRemove && !(role === "main" && view.subscription) && (
          <Remove
            title={
              role === "main" ? "Disconnect provider" : "Reset to main model"
            }
            disabled={save.disabled}
            press={() =>
              void save.run(async () => answerOf(await engine.once(remove, {})))
            }
          />
        )}
        {save.notice}
      </Card>
      {!!subscriptions.length && (
        <Section title="Subscriptions">
          {subscriptions.map((name) => (
            <Card key={name} style={{ paddingVertical: 6 }}>
              <Row
                title={plans[name]}
                detail={
                  view.subscription?.name === name
                    ? "Connected"
                    : "Use a sign-in on your Atlas server"
                }
                onPress={toggle(name)}
              />
              {open === name && (
                <Subscription view={view} name={name} role={role} />
              )}
            </Card>
          ))}
        </Section>
      )}
      <Section title="API providers and local models">
        {view.providers.map((p) => {
          const current = saved?.provider === p.name ? saved : null;
          return (
            <Card key={p.name} style={{ paddingVertical: 6 }}>
              <Row
                title={p.shown}
                detail={current?.model ?? undefined}
                onPress={toggle(p.name)}
              />
              {open === p.name && (
                <Provider
                  view={view}
                  role={role}
                  p={p}
                  model={current?.model}
                  address={current?.address}
                />
              )}
            </Card>
          );
        })}
      </Section>
      {role === "main" && view.recipients.length > 0 && (
        <Section title="Who receives your data">
          <Card>
            {view.recipients.map((r) => (
              <Row key={r.name} title={r.shown} detail={r.gets} />
            ))}
          </Card>
        </Section>
      )}
    </>
  );
}

function useEffort(view: ModelKeyView, role: Role) {
  const [effort, set] = useState<ReasoningEffort>(
    view.subagent && view.subagent.mode !== "inherit"
      ? view.subagent.effort
      : view.effort,
  );
  return {
    effort,
    field:
      role === "helpers" ? (
        <Choose
          label="Helper effort"
          options={efforts}
          select={set}
          value={effort}
        />
      ) : null,
  };
}

function Model({
  model,
  set,
  options,
}: {
  model: string;
  set: (s: string) => void;
  options: string[];
}) {
  return (
    <>
      {!!options.length && (
        <Choose
          options={options}
          value={model}
          label="Available models"
          select={set}
        />
      )}
      <Field
        value={model}
        onChangeText={set}
        placeholder="Model ID"
        accessibilityLabel="Model ID"
        autoCapitalize="none"
        autoCorrect={false}
      />
    </>
  );
}

function Subscription({
  name,
  role,
  view,
}: Context & { name: SubscriptionName }) {
  const { engine, online } = useAtlas();
  const save = useSave();
  const secret = useSecret();
  const { effort, field } = useEffort(view, role);
  const helper = role === "helpers";
  const [model, set] = useState(
    helper && view.subagent?.mode === "subscription"
      ? view.subagent.model
      : view.subscription?.name === name
        ? (view.subscription.model ?? "")
        : "",
  );
  const read = useQuery({
    queryKey: ["model", "programs"],
    enabled: online,
    queryFn: () => engine.request("model_key.programs", {}),
  });
  const info = read.data?.[name];
  const use = async (sign_in?: SignInFolder) => {
    const ok = await save.run(
      async () =>
        helper
          ? answerOf(
              await engine.once("model_key.save_subagent", {
                mode: "subscription",
                subscription: name,
                model: model.trim(),
                effort,
              }),
            )
          : answerOf(
              await engine.once("model_key.use_subscription", {
                name,
                model: model.trim() || null,
                sign_in,
                token: secret.key || null,
              }),
            ),
      secret.key,
    );
    if (ok) secret.clear();
  };
  return (
    <>
      <Load read={read} />
      {info && (
        <>
          {!helper && (
            <Label size={14} tone="muted">
              {info.state === "missing"
                ? "Install " +
                  (name === "claude" ? "Claude Code" : "Codex") +
                  " on the computer running Atlas."
                : info.state === "signed-out"
                  ? "Sign in on the computer running Atlas with " + info.sign_in
                  : info.account?.email || "Signed in on the Atlas server."}
            </Label>
          )}
          <Model model={model} set={set} options={info.models ?? []} />
          {field}
          {name === "claude" &&
            !helper &&
            secret.entry("Setup token (optional)")}
          {save.notice}
          {helper ? (
            <Button
              title="Use for helpers"
              primary
              busy={save.busy}
              disabled={save.disabled || !model.trim()}
              onPress={() => void use()}
            />
          ) : (
            <>
              {secret.key ? (
                <Button
                  title="Connect with token"
                  primary
                  disabled={save.disabled}
                  onPress={() => void use()}
                />
              ) : (
                <>
                  {info.atlas && (
                    <Button
                      title="Use Atlas sign-in"
                      primary
                      disabled={save.disabled}
                      onPress={() => void use("atlas")}
                    />
                  )}
                  {info.state === "signed-in" && (
                    <Button
                      title={"Use " + plans[name] + " sign-in"}
                      primary
                      disabled={save.disabled}
                      onPress={() => void use("program")}
                    />
                  )}
                </>
              )}
              <Button
                title="Check sign-in"
                busy={read.isFetching}
                disabled={save.disabled}
                onPress={() => void read.refetch()}
              />
            </>
          )}
        </>
      )}
    </>
  );
}

function Provider({
  view,
  role,
  p,
  model: existing,
  address: current,
}: Context & {
  p: ModelProviderView;
  model?: string | null;
  address?: string | null;
}) {
  const { engine, online } = useAtlas();
  const save = useSave();
  const secret = useSecret();
  const server = p.name === "model-server";
  const [address, setAddress] = useState(current ?? "");
  const [model, setModel] = useState(existing || p.models[0] || "");
  const [models, setModels] = useState<string[]>([]);
  const { effort, field } = useEffort(view, role);
  const local = useQuery({
    queryKey: ["model", "local-servers"],
    enabled: server && online,
    queryFn: () => engine.request("model_key.local_servers", {}),
  });
  const params = {
    provider: p.name,
    key: secret.key || null,
    address: server ? address.trim() : null,
  };
  const blocked =
    save.disabled || (server ? !address.trim() : !existing && !secret.key);
  const connect = async (keep = false) => {
    const next = { ...params, model: model.trim() };
    const ok = await save.run(async () => {
      if (role === "helpers")
        return answerOf(
          await engine.once("model_key.save_subagent", {
            ...next,
            mode: "provider",
            effort,
          }),
        );
      if (role === "background")
        return answerOf(await engine.once("model_key.save_background", next));
      return answerOf(
        await engine.once("model_key.save", {
          ...next,
          keep_subscription: keep,
        }),
      );
    }, secret.key);
    if (ok) secret.clear();
  };
  return (
    <>
      {p.free_tier && (
        <Label tone="muted" size={14}>
          {p.free_tier}
        </Label>
      )}
      {server && (
        <>
          <Label tone="muted" size={14}>
            Enter an address reachable from the Atlas server.
          </Label>
          <Load read={local} />
          {local.data?.servers.map((s) => (
            <Row
              key={s.address}
              title={s.name}
              detail={s.address}
              onPress={() => {
                secret.clear();
                setAddress(s.address);
                setModels(s.models);
                setModel(s.models[0] ?? "");
              }}
            />
          ))}
          <Field
            value={address}
            onChangeText={(v) => {
              secret.clear();
              setAddress(v);
              setModels([]);
            }}
            placeholder="Server address"
            accessibilityLabel="Server address"
            autoCapitalize="none"
            autoCorrect={false}
            keyboardType="url"
          />
        </>
      )}
      <KeyLink url={p.keys_page} />
      {secret.entry(
        existing
          ? "Replace key (optional)"
          : server
            ? "Server key (optional)"
            : "API key",
      )}
      <Button
        title="Refresh models"
        disabled={blocked}
        onPress={() =>
          void save.run(async () => {
            const items = await engine.request("model_key.models", params);
            setModels(items.models.map((m) => m.name));
            return {
              works: items.listed,
              said: items.listed
                ? "Models refreshed."
                : "Couldn’t load the live list. You can still enter a model ID.",
            };
          }, secret.key)
        }
      />
      <Model model={model} set={setModel} options={[...models, ...p.models]} />
      {field}
      {save.notice}
      {!server && (secret.key || role === "main") && (
        <Button
          title="Test key"
          disabled={blocked}
          onPress={() =>
            void save.run(
              () =>
                engine.request("model_key.test", {
                  provider: p.name,
                  key: params.key,
                }),
              secret.key,
            )
          }
        />
      )}
      <Button
        title={
          role === "main" && view.subscription
            ? "Switch to this provider"
            : "Save model"
        }
        primary
        busy={save.busy}
        disabled={blocked || !model.trim()}
        onPress={() => void connect()}
      />
      {role === "main" && view.subscription && (
        <Button
          title="Save and keep subscription"
          disabled={blocked || !model.trim()}
          onPress={() => void connect(true)}
        />
      )}
    </>
  );
}
