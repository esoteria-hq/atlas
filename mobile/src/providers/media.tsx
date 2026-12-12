import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Check } from "lucide-react-native";
import type {
  LocalSpeechModelView,
  LocalEmbeddingModelView,
  LocalAudioServerView,
  LocalVideoServerView,
} from "../../../desktop/src/contract/generated";
import { sizeOf } from "../../../desktop/src/renderer/lib/extras-words";
import { Button, Card, Field, Label, Row, Section } from "../ui";
import { useColors } from "../theme";
import { Load } from "../collections";
import { useAtlas } from "../runtime";
import { answerOf } from "../engine";
import { Choose, Remove, KeyLink, useSave, useSecret } from "./common";
import { downloading } from "./status";

export type MediaSection =
  "speech" | "embeddings" | "image" | "audio" | "video";

type Cloud<P extends string> = {
  id: string;
  name: string;
  model?: string;
  models?: string[];
  cannot?: string;
  provider: {
    id: P;
    name: string;
    keys_at: string;
    key_from: "key_file" | "environment" | null;
  };
};
type Actions<P extends string> = {
  test: (id: P, key?: string) => Promise<unknown>;
  save: (id: P, model: string, key?: string) => Promise<unknown>;
  remove: (id: P) => Promise<unknown>;
  choose: (model: string) => Promise<unknown>;
  savedOnly?: boolean;
};
function Provider<P extends string>({
  item,
  selected,
  actions,
}: {
  item: Cloud<P>;
  selected: boolean;
  actions: Actions<P>;
}) {
  const [open, show] = useState(false);
  const save = useSave();
  const secret = useSecret();
  const c = useColors();
  const { provider } = item;
  const stored = provider.key_from !== null;
  const [model, change] = useState(item.model ?? item.name);
  const test = () =>
    save.run(
      () => actions.test(provider.id, secret.key || undefined),
      secret.key,
    );
  const connect = async () => {
    if (
      await save.run(
        () => actions.save(provider.id, model.trim(), secret.key || undefined),
        secret.key,
      )
    )
      secret.clear();
  };
  return (
    <Card style={{ paddingVertical: 8 }}>
      <Row
        title={provider.name}
        detail={
          item.name + (selected ? " · In use" : stored ? " · Connected" : "")
        }
        end={selected ? <Check size={19} color={c.ink} /> : undefined}
        onPress={() => {
          secret.clear();
          show(!open);
        }}
      />
      {open && (
        <>
          {!!item.cannot && (
            <Label size={14} tone="muted">
              {item.cannot}
            </Label>
          )}
          {provider.key_from === "environment" && (
            <Label tone="muted" size={14}>
              The Atlas server supplies this key.
            </Label>
          )}
          {!!item.models?.length && (
            <Choose
              label="Model"
              value={model}
              options={item.models}
              select={change}
              disabled={save.busy}
            />
          )}
          <Field
            value={model}
            onChangeText={change}
            editable={!save.busy}
            accessibilityLabel="Model ID"
            placeholder="Model ID"
            autoCapitalize="none"
            autoCorrect={false}
          />
          <KeyLink url={provider.keys_at} />
          {secret.entry(stored ? "Replace key (optional)" : "API key")}
          {save.notice}
          {stored &&
            !selected &&
            !secret.key &&
            model === (item.model ?? item.name) && (
              <Button
                title="Use this model"
                primary
                disabled={save.disabled}
                onPress={() => void save.run(() => actions.choose(item.id))}
              />
            )}
          {(!actions.savedOnly || (stored && !secret.key)) && (
            <Button
              title="Test key"
              disabled={save.disabled || (!stored && !secret.key)}
              onPress={() => void test()}
            />
          )}
          <Button
            title="Check and save"
            primary
            disabled={
              save.disabled || !model.trim() || (!stored && !secret.key)
            }
            busy={save.busy}
            onPress={() => void connect()}
          />
          {provider.key_from === "key_file" && (
            <Remove
              title="Remove key"
              disabled={save.disabled}
              press={() => void save.run(() => actions.remove(provider.id))}
            />
          )}
        </>
      )}
    </Card>
  );
}

function Local({
  section,
  models,
  chosen,
}: {
  section: "speech" | "embeddings";
  models: (LocalSpeechModelView | LocalEmbeddingModelView)[];
  chosen: string | null;
}) {
  const { engine } = useAtlas();
  const save = useSave();
  const press = (
    op: "choose" | "download" | "cancel" | "delete",
    model: string,
  ) =>
    void save.run(
      async () => answerOf(await engine.once(`${section}.${op}`, { model })),
      "",
      op === "download" ? "Download requested." : "Updated.",
    );
  return (
    <Section title="On the Atlas server">
      <Label size={14} tone="muted">
        Downloads use storage on the computer running Atlas.
      </Label>
      {save.notice}
      {models.map((m) => (
        <Card key={m.id}>
          <Label strong>
            {m.name}
            {chosen === m.id ? " · Selected" : ""}
          </Label>
          <Label tone="muted" size={14}>
            {"summary" in m ? m.summary : m.languages_said} · {sizeOf(m.bytes)}
          </Label>
          {m.state === "downloading" ? (
            <>
              <Label>{downloading(m.received, m.total)}</Label>
              <Button
                title="Cancel download"
                disabled={save.disabled}
                onPress={() => press("cancel", m.id)}
              />
            </>
          ) : m.state === "installed" ? (
            <>
              {chosen !== m.id && (
                <Button
                  title="Use this model"
                  primary
                  disabled={save.disabled}
                  onPress={() => press("choose", m.id)}
                />
              )}
              <Remove
                title="Delete download"
                disabled={save.disabled}
                press={() => press("delete", m.id)}
              />
            </>
          ) : (
            <Button
              title={m.state === "failed" ? "Retry download" : "Download"}
              disabled={save.disabled}
              onPress={() => press("download", m.id)}
            />
          )}
        </Card>
      ))}
    </Section>
  );
}

function Server({
  section,
  server,
}: {
  section: "audio" | "video";
  server: LocalVideoServerView | LocalAudioServerView;
}) {
  const { engine } = useAtlas();
  const [address, set] = useState(server.address ?? "");
  const [model, change] = useState(server.model ?? "");
  const save = useSave();
  const secret = useSecret();
  return (
    <Section title="Your model server">
      <Card>
        <Label tone="muted">
          Use an address reachable from the computer running Atlas.
        </Label>
        <Field
          autoCapitalize="none"
          autoCorrect={false}
          keyboardType="url"
          value={address}
          onChangeText={set}
          placeholder="Server address"
          accessibilityLabel="Server address"
        />
        {!!server.models?.length && (
          <Choose
            label="Available models"
            value={model}
            options={server.models}
            select={change}
          />
        )}
        <Field
          autoCapitalize="none"
          autoCorrect={false}
          value={model}
          onChangeText={change}
          placeholder="Model ID"
          accessibilityLabel="Server model"
        />
        {secret.entry("Server key (optional)")}
        {save.notice}
        <Button
          title="Check and save server"
          primary
          disabled={save.disabled || !address.trim() || !model.trim()}
          busy={save.busy}
          onPress={() =>
            void save
              .run(
                async () =>
                  answerOf(
                    await engine.once(`${section}.save_server`, {
                      address: address.trim(),
                      model: model.trim(),
                      key: secret.key || null,
                    }),
                  ),
                secret.key,
              )
              .then((ok) => {
                if (ok) secret.clear();
              })
          }
        />
        {!!server.address && (
          <Remove
            title="Remove server"
            disabled={save.disabled}
            press={() =>
              void save.run(async () =>
                answerOf(await engine.once(`${section}.remove_server`, {})),
              )
            }
          />
        )}
      </Card>
    </Section>
  );
}

export function Media({ section }: { section: MediaSection }) {
  const { engine, online } = useAtlas();
  const read = useQuery({
    queryKey: ["model", section],
    enabled: online,
    queryFn: () => engine.request(`${section}.get`, {}),
    refetchInterval: (query) => {
      const result = query.state.data;
      return result &&
        "local" in result &&
        result.local.some((m) => m.state === "downloading")
        ? 2000
        : false;
    },
  });
  const result = read.data;
  const actions = {
    choose: async (model: string) =>
      answerOf(await engine.once(`${section}.choose`, { model })),
  };
  return (
    <>
      <Load read={read} />
      {result && "local" in result && (
        <Local
          section={section === "speech" ? "speech" : "embeddings"}
          models={result.local}
          chosen={result.chosen}
        />
      )}
      {result && (
        <Section title="Cloud providers">
          <Label tone="muted" size={14}>
            Atlas checks a new key with its provider before saving it on the
            server.
          </Label>
          {section === "speech" &&
            "cloud" in result &&
            !("active_mode" in result) &&
            result.cloud.map((item) => (
              <Provider
                key={item.id}
                item={item}
                selected={result.chosen === item.id}
                actions={{
                  ...actions,
                  savedOnly: true,
                  test: async (provider) =>
                    answerOf(
                      await engine.once("speech.test_key", { provider }),
                    ),
                  save: async (provider, model, key) =>
                    answerOf(
                      await engine.once("speech.save_key", {
                        provider,
                        model,
                        key,
                      }),
                    ),
                  remove: async (provider) =>
                    answerOf(
                      await engine.once("speech.remove_key", { provider }),
                    ),
                }}
              />
            ))}
          {section === "embeddings" &&
            "active_mode" in result &&
            result.cloud.map((item) => (
              <Provider
                key={item.id}
                item={item}
                selected={result.chosen === item.id}
                actions={{
                  ...actions,
                  savedOnly: true,
                  test: async (provider) =>
                    answerOf(
                      await engine.once("embeddings.test_key", { provider }),
                    ),
                  save: async (provider, model, key) =>
                    answerOf(
                      await engine.once("embeddings.save_key", {
                        provider,
                        model,
                        key,
                      }),
                    ),
                  remove: async (provider) =>
                    answerOf(
                      await engine.once("embeddings.remove_key", { provider }),
                    ),
                }}
              />
            ))}
          {section !== "speech" &&
            section !== "embeddings" &&
            "models" in result &&
            result.models.map((item) => (
              <Provider
                key={item.id}
                item={item}
                selected={result.chosen === item.id}
                actions={{
                  ...actions,
                  test: (provider, key) =>
                    engine.request(`${section}.test_key`, { provider, key }),
                  save: async (provider, model, key) =>
                    answerOf(
                      await engine.once(`${section}.save_key`, {
                        provider,
                        model,
                        key,
                      }),
                    ),
                  remove: async (provider) =>
                    answerOf(
                      await engine.once(`${section}.remove_key`, { provider }),
                    ),
                }}
              />
            ))}
        </Section>
      )}
      {result &&
        "server" in result &&
        (section === "video" || section === "audio") && (
          <Server
            key={result.server.address}
            section={section}
            server={result.server}
          />
        )}
    </>
  );
}
