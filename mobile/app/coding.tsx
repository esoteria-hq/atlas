import { useState } from "react";
import { router } from "expo-router";
import { useQuery } from "@tanstack/react-query";
import { Check, Plus } from "lucide-react-native";
import type {
  CodingHarnessItem,
  CodingHarnessPreset,
  CodingJobPlace,
} from "../../desktop/src/contract/generated";
import { Button, Card, Field, Label, Page, Row, Section } from "../src/ui";
import { useColors } from "../src/theme";
import { Load } from "../src/collections";
import { useAtlas } from "../src/runtime";
import { answerOf } from "../src/engine";
import { Remove, useSave } from "../src/providers/common";
import { splitLines } from "../src/providers/status";
type Draft = CodingHarnessItem | CodingHarnessPreset | "new";

export default function Coding() {
  const { engine, online } = useAtlas();
  const c = useColors();
  const save = useSave();
  const [draft, set] = useState<Draft>();
  const [open, show] = useState("");
  const read = useQuery({
    queryKey: ["model", "coding"],
    enabled: online,
    queryFn: () => engine.request("coding_harness.read", {}),
  });
  const view = read.data;
  const defaults = (agent: string, place?: CodingJobPlace) =>
    void save.run(async () =>
      answerOf(
        await engine.once("coding_harness.set_default", { agent, place }),
      ),
    );
  const check = <Check size={19} color={c.ink} />;
  if (draft) return <Edit draft={draft} close={() => set(undefined)} />;
  return (
    <Page
      back
      title="Coding"
      refresh={() => void read.refetch()}
      refreshing={read.isRefetching}
    >
      <Load read={read} />
      {view && (
        <>
          <Section title="Run coding jobs on">
            <Card>
              <Row
                title={view.computer_name || "Connected computer"}
                detail={
                  view.computer_connected
                    ? "Connected"
                    : "Enable Commands in Connectors"
                }
                end={view.default_place === "mac" ? check : undefined}
                onPress={
                  save.disabled
                    ? undefined
                    : () =>
                        view.computer_connected
                          ? defaults(view.default_agent, "mac")
                          : router.push("/connectors")
                }
              />
              {view.has_cloud_computer && (
                <Row
                  title="Cloud computer"
                  end={
                    view.default_place === "cloud_computer" ? check : undefined
                  }
                  onPress={
                    save.disabled
                      ? undefined
                      : () => defaults(view.default_agent, "cloud_computer")
                  }
                />
              )}
            </Card>
            {save.notice}
          </Section>
          <Section title="Coding agents">
            {view.harnesses?.map((item) => (
              <Card key={item.id} style={{ paddingVertical: 6 }}>
                <Row
                  title={item.name}
                  detail={[
                    item.installed === false
                      ? "Not found"
                      : item.installed
                        ? "Ready"
                        : item.command,
                    item.id === view.default_agent ? "Default" : null,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                  end={view.default_agent === item.id ? check : undefined}
                  onPress={() => show(open === item.id ? "" : item.id)}
                />
                {open === item.id && (
                  <>
                    <Label size={14} tone="muted">
                      {item.summary}
                    </Label>
                    {item.id !== view.default_agent && (
                      <Button
                        title="Set as default"
                        primary
                        disabled={save.disabled}
                        onPress={() => defaults(item.id)}
                      />
                    )}
                    {item.removable && (
                      <>
                        <Button
                          title="Edit agent"
                          disabled={save.disabled}
                          onPress={() => set(item)}
                        />
                        <Remove
                          title="Remove agent"
                          disabled={save.disabled}
                          press={() =>
                            void save.run(async () =>
                              answerOf(
                                await engine.once("coding_harness.remove", {
                                  id: item.slug ?? item.id,
                                }),
                              ),
                            )
                          }
                        />
                      </>
                    )}
                  </>
                )}
              </Card>
            ))}
            <Button
              icon={Plus}
              title="Add custom agent"
              disabled={save.disabled}
              onPress={() => set("new")}
            />
          </Section>
          <Section title="Add from presets">
            {view.presets
              ?.filter((p) => !view.harnesses?.some((h) => h.slug === p.id))
              .map((p) => (
                <Card key={p.id} style={{ paddingVertical: 4 }}>
                  <Row
                    title={p.name}
                    detail={p.description}
                    onPress={save.disabled ? undefined : () => set(p)}
                  />
                </Card>
              ))}
          </Section>
        </>
      )}
    </Page>
  );
}

function Edit({ draft, close }: { draft: Draft; close: () => void }) {
  const { engine } = useAtlas();
  const save = useSave();
  const item = draft === "new" ? null : draft;
  const editing = item && "kind" in item;
  const [id, identify] = useState(
    editing ? (item.slug ?? item.id.replace(/^acp:/, "")) : (item?.id ?? ""),
  );
  const [name, rename] = useState(item?.name ?? "");
  const [command, run] = useState(item?.command ?? "");
  const [args, setArgs] = useState(item?.args?.join("\n") ?? "");
  const [dirs, setDirs] = useState(item?.state_dirs?.join("\n") ?? "");
  const [model, change] = useState(editing ? (item.model ?? "") : "");
  const submit = async () => {
    if (
      await save.run(async () =>
        answerOf(
          await engine.once("coding_harness.save", {
            id: id.trim(),
            name: name.trim(),
            command: command.trim(),
            args: splitLines(args),
            state_dirs: splitLines(dirs),
            model: model.trim() || null,
          }),
        ),
      )
    )
      close();
  };
  const input = (
    title: string,
    value: string,
    set: (next: string) => void,
    multi = false,
    editable = true,
  ) => (
    <>
      <Label size={14}>{title}</Label>
      <Field
        accessibilityLabel={title}
        value={value}
        onChangeText={set}
        multiline={multi}
        editable={editable && !save.busy}
        autoCapitalize="none"
        autoCorrect={false}
      />
    </>
  );
  return (
    <Page title={editing ? "Edit agent" : "Add agent"}>
      <Label tone="muted" size={14}>
        Use an ACP agent installed on your coding computer. Enter one argument
        or state folder per line. Keep secrets out of these fields.
      </Label>
      <Card>
        {input("Name", name, rename)}
        {input("Agent ID", id, identify, false, !editing)}
        {input("Command", command, run)}
        {input("Arguments", args, setArgs, true)}
        {input("State folders", dirs, setDirs, true)}
        {input("Model (optional)", model, change)}
      </Card>
      {save.notice}
      <Button
        title="Save agent"
        primary
        busy={save.busy}
        disabled={
          save.disabled || !id.trim() || !name.trim() || !command.trim()
        }
        onPress={() => void submit()}
      />
      <Button title="Cancel" disabled={save.busy} onPress={close} />
    </Page>
  );
}
