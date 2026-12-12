import { useState } from "react";
import { View, Share } from "react-native";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { openBrowserAsync } from "expo-web-browser";
import type {
  ConnectorView,
  ConnectionView,
  ConnectorSetting,
  PermissionLevelSetParams,
  ConnectionStartResult,
} from "../../../desktop/src/contract/generated";
import { useAtlas } from "../runtime";
import { answerOf } from "../engine";
import { Field, Label, Row, Card, Problem, Button, Section } from "../ui";
import { Filters, Load } from "../collections";
import { authorizationURL, valuesFor } from "./settings";

function Inputs({
  fields,
  answers,
  set,
}: {
  fields: ConnectorSetting[];
  answers: Record<string, string>;
  set: (value: Record<string, string>) => void;
}) {
  return (
    <>
      {fields.map((f) => {
        const value = answers[f.id] ?? f.default ?? "";
        const change = (next: string) => set({ ...answers, [f.id]: next });
        return (
          <View style={{ gap: 6 }} key={f.id}>
            <Label>{f.label}</Label>
            {!!f.help && (
              <Label tone="muted" size={14}>
                {f.help}
              </Label>
            )}
            {f.kind === "choice" ? (
              <Filters
                current={value}
                items={Object.fromEntries(
                  f.choices.map((c) => [c.value, c.label]),
                )}
                onSelect={change}
              />
            ) : (
              <Field
                accessibilityLabel={f.label}
                secureTextEntry={f.secret}
                value={value}
                autoCorrect={false}
                autoCapitalize="none"
                keyboardType={f.kind === "number" ? "decimal-pad" : "default"}
                onChangeText={change}
              />
            )}
          </View>
        );
      })}
    </>
  );
}
function Access({ connection_id }: { connection_id: string }) {
  const { engine, online } = useAtlas();
  const client = useQueryClient();
  const queryKey = ["connections", "tools", connection_id];
  const read = useQuery({
    queryKey,
    enabled: online,
    queryFn: () => engine.request("permission_levels.read", { connection_id }),
  });
  const update = useMutation({
    mutationFn: async (
      value: Omit<PermissionLevelSetParams, "connection_id">,
    ) =>
      answerOf(
        await engine.once("permission_levels.set", {
          ...value,
          connection_id,
          expected_revision: read.data?.revision,
        }),
      ),
    onSuccess: (data) => client.setQueryData(queryKey, data),
    onError: () => void read.refetch(),
  });
  const disabled = !online || update.isPending;
  return (
    <Section title="What Atlas may do">
      <Load read={read} />
      <Problem error={update.error} />
      {read.data?.actions.map((action) => (
        <View key={action.id} style={{ gap: 8 }}>
          <Row
            title={action.label}
            detail={action.about}
            end={<Label strong>{action.enabled ? "On" : "Off"}</Label>}
            onPress={
              disabled
                ? undefined
                : () =>
                    update.mutate({
                      action: action.id,
                      enabled: !action.enabled,
                    })
            }
          />
          {action.always_asks && (
            <Label size={14} tone="muted">
              Always asks for approval
            </Label>
          )}
          {action.enabled && action.leveled && !action.always_asks && (
            <Filters
              items={{
                needs_approval: "Ask me",
                auto_review: "Auto-review",
                always_allow: "Allow",
              }}
              current={action.level}
              onSelect={(level) => {
                if (!disabled) update.mutate({ action: action.id, level });
              }}
            />
          )}
          {action.makes_drafts && action.enabled && (
            <Button
              title={action.drafts_off ? "Allow drafts" : "Turn drafts off"}
              onPress={() =>
                update.mutate({
                  action: action.id,
                  drafts_off: !action.drafts_off,
                })
              }
              disabled={disabled}
            />
          )}
        </View>
      ))}
    </Section>
  );
}
function Account({
  connection,
  fields,
}: {
  connection: ConnectionView;
  fields: ConnectorSetting[];
}) {
  const { engine, online } = useAtlas();
  const client = useQueryClient();
  const [mode, set] = useState<"remove" | "access" | "settings">();
  const [values, change] = useState(connection.settings);
  const connection_id = connection.id;
  const save = useMutation({
    mutationFn: async () => {
      if (mode === "remove")
        return answerOf(
          await engine.once("connection.remove", { connection_id }),
        );
      return answerOf(
        await engine.once("connection.update", {
          connection_id,
          settings: valuesFor(fields, values).settings,
        }),
      );
    },
    onSuccess: () => {
      set(undefined);
      void client.invalidateQueries({ queryKey: ["connections"] });
    },
  });
  return (
    <Card>
      <Label strong>
        {connection.address || connection.name || "Connected"}
      </Label>
      {!!connection.products.length && (
        <Label tone="muted">{connection.products.join(" · ")}</Label>
      )}
      {connection.problem && <Label tone="error">{connection.problem}</Label>}
      {connection.notice && <Label tone="secondary">{connection.notice}</Label>}
      {!mode ? (
        <>
          <Row title="Permissions" onPress={() => set("access")} />
          {!!fields.length && (
            <Row title="Connection settings" onPress={() => set("settings")} />
          )}
          <Button
            title="Disconnect"
            destructive
            onPress={() => set("remove")}
          />
        </>
      ) : (
        <>
          {mode === "access" ? (
            <Access connection_id={connection.id} />
          ) : (
            <>
              {mode === "settings" ? (
                <Inputs fields={fields} answers={values} set={change} />
              ) : (
                <Label>
                  Disconnect this account from Atlas on all devices?
                </Label>
              )}
              <Problem error={save.error} />
              <Button
                title={
                  mode === "remove" ? "Confirm disconnect" : "Save changes"
                }
                disabled={!online}
                busy={save.isPending}
                destructive={mode === "remove"}
                onPress={() => save.mutate()}
              />
            </>
          )}
          <Button
            title={mode === "access" ? "Done" : "Cancel"}
            disabled={save.isPending}
            onPress={() => {
              save.reset();
              set(undefined);
            }}
          />
        </>
      )}
    </Card>
  );
}
export function Setup({ connector: c }: { connector: ConnectorView }) {
  const { engine, online } = useAtlas();
  const client = useQueryClient();
  const [key, paste] = useState("");
  const [answers, set] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      c.settings
        .filter((f) => f.default !== null)
        .map((f) => [f.id, f.default!]),
    ),
  );
  const [device, show] = useState<ConnectionStartResult>();
  const [own, toggle] = useState(false);
  const [clientId, identify] = useState("");
  const [secret, enter] = useState("");
  const before = c.settings.filter((f) => f.asked === "before_sign_in");
  const withKey = c.settings.filter((f) => f.asked === "with_key");
  const custom = c.connects_by === "key" ? null : c.own_app;
  const refresh = () => client.invalidateQueries({ queryKey: ["connections"] });
  const change = useMutation({
    mutationFn: async (
      action: "invite" | "sign-in" | "key" | "browser" | "custom" | "refresh",
    ) => {
      if (action === "key" && c.connects_by !== "sign_in") {
        const result = answerOf(
          await engine.once("connection.add_key", {
            connector: c.id,
            key: key.trim(),
            ...valuesFor(withKey, answers),
          }),
        );
        if (!result.connection)
          throw new Error(result.refused || "Check this key and try again.");
        paste("");
        set({});
        return;
      }
      if (c.connects_by === "key") return;
      const provider = c.id;
      if (action === "custom" && custom) {
        if (custom.kind === "client")
          answerOf(
            await engine.once("connector.own_app.save", {
              provider,
              client_id: clientId.trim(),
              client_secret: secret.trim(),
            }),
          );
        else
          answerOf(
            await engine.once("connector.own_app.connect", {
              provider,
              token: secret.trim(),
            }),
          );
        enter("");
        identify("");
        toggle(false);
        return;
      }
      if (action === "invite") {
        const invite = answerOf(
          await engine.once("connection.invite", { provider }),
        );
        await Share.share({ message: invite.url });
        return;
      }
      if (action === "sign-in" || action === "browser") {
        const result =
          action === "browser" && device
            ? device
            : answerOf(
                await engine.once("connection.start", {
                  provider,
                  settings: valuesFor(before, answers).settings,
                }),
              );
        const url = authorizationURL(provider, result.url, result.sign_in_host);
        if (result.device && action === "sign-in") {
          show(result);
          return;
        }
        await openBrowserAsync(url);
      }
      const state = await engine.request("connection.list", {});
      if (state.sign_in_problem?.provider === provider)
        throw new Error(state.sign_in_problem.text);
      if (
        state.connections.some(
          (row) => row.provider === provider && row.state === "connected",
        )
      )
        show(undefined);
    },
    onSettled: () => void refresh(),
  });
  const disabled = !online || change.isPending;
  return (
    <>
      <Label>{c.what}</Label>
      {!!(c.reads || c.may_draft) && (
        <Card style={{ paddingVertical: 6, gap: 2 }}>
          {!!c.reads && <Row title="Reads" detail={c.reads} />}
          {!!c.may_draft && <Row title="When you ask" detail={c.may_draft} />}
        </Card>
      )}
      {c.connections.map((row) => (
        <Account
          key={row.id}
          connection={row}
          fields={c.settings.filter((f) => f.asked === "after_key")}
        />
      ))}
      <Problem error={change.error} />
      {c.why && <Label tone="muted">{c.why}</Label>}
      {c.connects_by !== "key" && c.offered && (
        <Card>
          <Inputs fields={before} answers={answers} set={set} />
          {device?.device ? (
            <>
              <Label>Enter this code on the provider’s page.</Label>
              <Label selectable strong size={24}>
                {device.device.user_code}
              </Label>
              <Button
                primary
                title="Open sign-in page"
                onPress={() => change.mutate("browser")}
                disabled={disabled}
              />
              <Button
                title="Check connection"
                onPress={() => change.mutate("refresh")}
                disabled={disabled}
              />
            </>
          ) : (
            <Button
              primary
              title={"Sign in with " + c.name}
              disabled={disabled}
              onPress={() => change.mutate("sign-in")}
            />
          )}
          {c.admin_invite && (
            <Button
              title="Share admin invitation"
              disabled={disabled}
              onPress={() => change.mutate("invite")}
            />
          )}
        </Card>
      )}
      {c.connects_by !== "sign_in" && c.offered && (
        <Card>
          {c.key_help && <Label tone="secondary">{c.key_help.words}</Label>}
          <Field
            secureTextEntry
            value={key}
            placeholder="API key"
            autoCorrect={false}
            autoCapitalize="none"
            onChangeText={paste}
          />
          <Inputs fields={withKey} answers={answers} set={set} />
          <Button
            primary
            title="Connect with key"
            disabled={disabled || !key.trim()}
            onPress={() => change.mutate("key")}
          />
        </Card>
      )}
      {custom && (
        <Section title="Your own app">
          <Button
            title={own ? "Close setup" : "Set up your own app"}
            onPress={() => {
              toggle(!own);
              enter("");
            }}
          />
          {own && (
            <Card>
              {custom.steps.map((step, i) => (
                <Label key={i}>{step}</Label>
              ))}
              {custom.kind === "client" ? (
                <>
                  <Label selectable>{custom.return_address}</Label>
                  <Field
                    placeholder="Client ID"
                    value={clientId}
                    onChangeText={identify}
                    autoCapitalize="none"
                    autoCorrect={false}
                  />
                </>
              ) : (
                <Label selectable>{custom.manifest}</Label>
              )}
              <Field
                placeholder={
                  custom.kind === "client" ? "Client secret" : custom.token_name
                }
                secureTextEntry
                autoCorrect={false}
                autoCapitalize="none"
                value={secret}
                onChangeText={enter}
              />
              <Button
                primary
                title="Save"
                disabled={
                  disabled ||
                  !secret.trim() ||
                  (custom.kind === "client" && !clientId.trim())
                }
                onPress={() => change.mutate("custom")}
              />
            </Card>
          )}
        </Section>
      )}
    </>
  );
}
