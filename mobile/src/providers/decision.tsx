import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Check } from "lucide-react-native";
import type { DecisionProviderView } from "../../../desktop/src/contract/generated";
import { Button, Card, Field, Label, Row, Section } from "../ui";
import { useColors } from "../theme";
import { Load } from "../collections";
import { useAtlas } from "../runtime";
import { answerOf } from "../engine";
import { Choose, Remove, KeyLink, useSave, useSecret } from "./common";

const modes = [
  ["off", "No filter", "Send events directly to the language model."],
  ["llm", "Use language model", "Check each event before waking Atlas."],
  ["auto", "Automatic", "Let Atlas choose how to filter events."],
] as const;
export function Decision() {
  const { engine, online } = useAtlas();
  const c = useColors();
  const save = useSave();
  const [open, show] = useState("");
  const read = useQuery({
    queryKey: ["model", "decision"],
    enabled: online,
    queryFn: () => engine.request("decision.get", {}),
  });
  const current = read.data;
  if (!current) return <Load read={read} />;
  return (
    <>
      <Load read={read} />
      <Section title="Active filter">
        <Card>
          <Label strong>{current.active_label}</Label>
          {modes.map(([provider, title, detail]) => (
            <Row
              key={provider}
              title={title}
              detail={detail}
              end={
                current.raw_provider === provider ? (
                  <Check color={c.ink} size={19} />
                ) : undefined
              }
              onPress={
                save.disabled || current.raw_provider === provider
                  ? undefined
                  : () =>
                      void save.run(async () =>
                        answerOf(
                          await engine.once("decision.choose", { provider }),
                        ),
                      )
              }
            />
          ))}
          {save.notice}
        </Card>
      </Section>
      <Section title="Dedicated filter">
        <Label tone="muted" size={14}>
          Use a separate model to decide which app events need attention. Atlas
          can fall back to your language model.
        </Label>
        {current.providers.map((p) => (
          <Card key={p.id} style={{ paddingVertical: 6 }}>
            <Row
              title={p.name}
              detail={p.selected_model || p.badge}
              end={
                current.active_provider === p.id ? (
                  <Check color={c.ink} size={19} />
                ) : undefined
              }
              onPress={() => show(open === p.id ? "" : p.id)}
            />
            {open === p.id && <FilterEditor p={p} />}
          </Card>
        ))}
      </Section>
    </>
  );
}
function FilterEditor({ p }: { p: DecisionProviderView }) {
  const { engine } = useAtlas();
  const save = useSave();
  const secret = useSecret();
  const [model, change] = useState(p.selected_model);
  const [base, set] = useState(p.base_url ?? "");
  const connect = async () => {
    if (
      await save.run(
        async () =>
          answerOf(
            await engine.once("decision.choose", {
              provider: p.id,
              model: model.trim(),
              ...(p.is_local
                ? { base_url: base.trim() || null }
                : { key: secret.key || null }),
            }),
          ),
        secret.key,
      )
    )
      secret.clear();
  };
  return (
    <>
      {p.models.length > 0 && (
        <Choose
          options={p.models}
          label="Model"
          value={model}
          select={change}
        />
      )}
      <Field
        value={model}
        onChangeText={change}
        placeholder="Model ID"
        accessibilityLabel="Model ID"
        autoCapitalize="none"
        autoCorrect={false}
      />
      {p.is_local ? (
        <Field
          value={base}
          onChangeText={set}
          placeholder="Server address"
          accessibilityLabel="Server address"
          keyboardType="url"
          autoCapitalize="none"
          autoCorrect={false}
        />
      ) : (
        <>
          <KeyLink url={p.keys_at} />
          {p.reuses_language_key && (
            <Label tone="muted" size={14}>
              Atlas can reuse your language model key.
            </Label>
          )}
          {secret.entry(p.connected ? "Override key (optional)" : "API key")}
        </>
      )}
      {save.notice}
      <Button
        title="Use for decisions"
        primary
        busy={save.busy}
        disabled={
          save.disabled ||
          !model.trim() ||
          !(p.is_local || p.connected || p.reuses_language_key || secret.key)
        }
        onPress={() => void connect()}
      />
      {p.key_from === "key_file" && (
        <Remove
          title="Remove key"
          disabled={save.disabled}
          press={() =>
            void save.run(async () =>
              answerOf(
                await engine.once("decision.remove_key", { provider: p.id }),
              ),
            )
          }
        />
      )}
    </>
  );
}
