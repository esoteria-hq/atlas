import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { View } from "react-native";
import { useAtlas } from "../runtime";
import { answerOf } from "../engine";
import { Section, Label, Row, Field, Button, Card, Problem } from "../ui";
import { Load, Filters } from "../collections";
import { writing } from "./preferences";
import type {
  AutoReviewRule,
  AutoReviewRuleKind,
  BringingPage,
  DecisionProvider,
  StandingCheck,
  BringingLesson,
} from "../../../desktop/src/contract/generated";
const groups = {
  ask_first: "Ask first",
  allow_automatically: "Allow automatically",
};
export function Rules() {
  const { engine, online } = useAtlas();
  const client = useQueryClient();
  const [item, select] = useState<
    Pick<AutoReviewRule, "kind" | "text"> & { id?: string }
  >();
  const read = useQuery({
    queryKey: ["review", "rules"],
    enabled: online,
    queryFn: () => engine.request("auto_review.read", {}),
  });
  const counts = useQuery({
    queryKey: ["review", "numbers"],
    enabled: online,
    queryFn: () => engine.request("auto_review.numbers", {}),
  });
  const save = useMutation({
    mutationFn: async (remove: boolean) => {
      if (!item) throw new Error("Choose a rule.");
      if (remove && item.id)
        return answerOf(
          await engine.once("auto_review.remove_rule", { rule_id: item.id }),
        );
      const rule = { text: item.text.trim(), kind: item.kind };
      if (item.id)
        return answerOf(
          await engine.once("auto_review.edit_rule", {
            rule_id: item.id,
            ...rule,
          }),
        );
      return answerOf(await engine.once("auto_review.add_rule", rule));
    },
    onSuccess: (value) => {
      client.setQueryData(["review", "rules"], value);
      select(undefined);
    },
  });
  return (
    <>
      <Load read={read} />
      {counts.data && (
        <Card>
          <Label strong>Last {counts.data.days} days</Label>
          <Label>
            {counts.data.checked} reviewed · {counts.data.allowed} allowed ·{" "}
            {counts.data.stopped} stopped
          </Label>
        </Card>
      )}
      <Label tone="muted">
        Tell Atlas when to ask before acting. Mandatory reviews still apply.
      </Label>
      {item ? (
        <Card>
          <Filters
            items={groups}
            current={item.kind}
            onSelect={(kind) => select({ ...item, kind })}
          />
          <Field
            multiline
            value={item.text}
            onChangeText={(text) => select({ ...item, text })}
            placeholder="Describe the action and when this applies"
            style={{ minHeight: 110 }}
          />
          <Problem error={save.error} />
          <Button
            title="Save rule"
            primary
            disabled={!online || !item.text.trim()}
            busy={save.isPending}
            onPress={() => save.mutate(false)}
          />
          {item.id && (
            <Button
              title="Remove rule"
              destructive
              disabled={!online || save.isPending}
              onPress={() => save.mutate(true)}
            />
          )}
          <Button
            title="Cancel"
            disabled={save.isPending}
            onPress={() => {
              save.reset();
              select(undefined);
            }}
          />
        </Card>
      ) : (
        read.data &&
        (Object.keys(groups) as AutoReviewRuleKind[]).map((kind) => (
          <Section key={kind} title={groups[kind]}>
            {read.data![kind].map((rule) => (
              <Row
                key={rule.id}
                title={rule.text}
                onPress={() => select(rule)}
              />
            ))}
            <Button
              title="Add rule"
              onPress={() => select({ kind, text: "" })}
            />
          </Section>
        ))
      )}
    </>
  );
}
export function Bringing() {
  const { engine, online } = useAtlas();
  const read = useQuery({
    queryKey: ["bringing"],
    enabled: online,
    queryFn: () => engine.request("bringing.read", {}),
  });
  return (
    <>
      <Load read={read} />
      {read.data && <Choices data={read.data} />}
    </>
  );
}
function Choices({ data }: { data: BringingPage }) {
  const { engine, online } = useAtlas();
  const client = useQueryClient();
  const [start, from] = useState(data.hours?.start ?? "");
  const [end, to] = useState(data.hours?.end ?? "");
  const [limit, cap] = useState(String(data.notifications_a_day ?? ""));
  const [check, type] = useState("");
  const [lesson, edit] = useState<BringingLesson>();
  const [words, write] = useState("");
  const change = useMutation({
    mutationFn: async (
      action:
        | { level: BringingPage["level"] }
        | { decision: DecisionProvider }
        | { remove: StandingCheck }
        | { forget: string }
        | "hours"
        | "check"
        | "correct"
        | "valuation",
    ) => {
      if (action === "hours")
        return answerOf(
          await engine.once(
            "bringing.set_writing_first",
            writing(start, end, limit),
          ),
        );
      if (action === "check")
        return answerOf(
          await engine.once("bringing.add_check", { check: check.trim() }),
        );
      if (action === "valuation")
        return answerOf(
          await engine.once("bringing.set_card_valuation", {
            enabled: !data.card_valuation,
          }),
        );
      if (action === "correct")
        return answerOf(
          await engine.once("bringing.correct_lesson", {
            line: lesson!.words,
            words: words.trim(),
          }),
        );
      if ("forget" in action)
        return answerOf(
          await engine.once("bringing.remove_lesson", { line: action.forget }),
        );
      if ("remove" in action)
        return answerOf(
          await engine.once("bringing.remove_check", action.remove),
        );
      if ("decision" in action)
        return answerOf(
          await engine.once("bringing.set_decision", {
            provider: action.decision,
          }),
        );
      return answerOf(await engine.once("bringing.set_level", action));
    },
    onSuccess: (value, action) => {
      client.setQueryData(["bringing"], value);
      if (action === "check") type("");
      if (
        action === "correct" ||
        (typeof action === "object" && "forget" in action)
      )
        edit(undefined);
    },
  });
  const disabled = !online || change.isPending;
  return (
    <>
      <Section title="How often should Atlas reach out?">
        <Filters
          items={{ quiet: "Quiet", balanced: "Balanced", eager: "Eager" }}
          current={data.level}
          onSelect={(level) => {
            if (!disabled) change.mutate({ level });
          }}
        />
      </Section>
      <Problem error={change.error} />
      <Section title="When Atlas may write first">
        <Card>
          <Label size={14} tone="muted">
            Use your local time. Leave both blank for any hour.
          </Label>
          <View style={{ flexDirection: "row", gap: 8 }}>
            <Field
              accessibilityLabel="From"
              value={start}
              onChangeText={from}
              placeholder="09:00"
              style={{ flex: 1 }}
            />
            <Field
              accessibilityLabel="Until"
              value={end}
              onChangeText={to}
              placeholder="18:00"
              style={{ flex: 1 }}
            />
          </View>
          <Label>Daily notifications</Label>
          <Field
            accessibilityLabel="Daily notifications"
            keyboardType="number-pad"
            value={limit}
            onChangeText={cap}
            placeholder={"Default · " + data.default_notifications_a_day}
          />
          <Button
            title="Save schedule"
            primary
            disabled={disabled}
            onPress={() => change.mutate("hours")}
          />
        </Card>
      </Section>
      <Section title="Watch list">
        {data.standing_checks.map((item, i) => (
          <Card key={i}>
            <Label>{item.check}</Label>
            <Button
              title="Remove check"
              disabled={disabled}
              onPress={() => change.mutate({ remove: item })}
            />
          </Card>
        ))}
        <Field
          value={check}
          onChangeText={type}
          placeholder="What should Atlas watch for?"
        />
        <Button
          title="Add check"
          disabled={disabled || !check.trim()}
          onPress={() => change.mutate("check")}
        />
      </Section>
      {!!data.lessons?.length && (
        <Section title="What Atlas noticed">
          {data.lessons.map((item) =>
            lesson?.words === item.words ? (
              <Card key={item.words}>
                <Field multiline value={words} onChangeText={write} />
                <Button
                  title="Save correction"
                  disabled={disabled || !words.trim()}
                  onPress={() => change.mutate("correct")}
                />
                <Button
                  title="Remove"
                  disabled={disabled}
                  destructive
                  onPress={() => change.mutate({ forget: item.words })}
                />
                <Button title="Cancel" onPress={() => edit(undefined)} />
              </Card>
            ) : (
              <Row
                key={item.words}
                title={item.shown}
                detail={item.record}
                onPress={() => {
                  edit(item);
                  write(item.shown);
                }}
              />
            ),
          )}
        </Section>
      )}
      <Section title="Decision filter">
        <Filters
          items={{
            auto: "Automatic",
            llm: "Language model",
            typesafe: "Typesafe",
            off: "Off",
          }}
          current={data.decision.provider}
          onSelect={(decision) => {
            if (!disabled) change.mutate({ decision });
          }}
        />
        {data.card_valuation !== undefined && (
          <Row
            title="Estimate the value of cards"
            detail={data.card_valuation ? "On" : "Off"}
            onPress={disabled ? undefined : () => change.mutate("valuation")}
          />
        )}
        <Label tone="muted" size={14}>
          Event delivery · {data.webhooks.effective}
        </Label>
      </Section>
    </>
  );
}
