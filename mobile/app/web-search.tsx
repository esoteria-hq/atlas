import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Check } from "lucide-react-native";
import type { WebProviderView } from "../../desktop/src/contract/generated";
import { Button, Card, Label, Page, Row, Section } from "../src/ui";
import { useColors } from "../src/theme";
import { Load } from "../src/collections";
import { useAtlas } from "../src/runtime";
import { answerOf } from "../src/engine";
import { Remove, KeyLink, useSave, useSecret } from "../src/providers/common";

export default function WebSearch() {
  const { engine, online } = useAtlas();
  const c = useColors();
  const [open, show] = useState("");
  const read = useQuery({
    queryKey: ["model", "web-search"],
    enabled: online,
    queryFn: () => engine.request("web_search.get", {}),
  });
  const view = read.data;
  return (
    <Page
      back
      title="Web search"
      refresh={() => void read.refetch()}
      refreshing={read.isRefetching}
    >
      <Load read={read} />
      {view && (
        <>
          <Label tone="muted" size={15}>
            {view.in_use
              ? "Atlas uses " +
                view.providers.find((p) => p.id === view.in_use)?.name +
                " for web searches."
              : "Choose a service to search the web and read pages for Atlas."}
          </Label>
          <Section title="Search providers">
            {view.providers.map((p) => {
              const selected = p.id === view.in_use;
              const unsupported = p.id === "free" && !view.browser;
              return (
                <Card key={p.id} style={{ paddingVertical: 6 }}>
                  <Row
                    title={p.name}
                    detail={
                      unsupported
                        ? "Atlas browser unavailable"
                        : (p.does.includes("pages")
                            ? "Search and page reading"
                            : "Search only") +
                          (selected
                            ? " · In use"
                            : p.key_from
                              ? " · Connected"
                              : "")
                    }
                    end={
                      selected ? <Check size={18} color={c.ink} /> : undefined
                    }
                    onPress={() => show(open === p.id ? "" : p.id)}
                  />
                  {open === p.id && (
                    <>
                      <Label tone="muted" size={14}>
                        {p.about}
                      </Label>
                      {unsupported ? (
                        <Label size={14}>
                          Set up the browser on your Atlas server to use free
                          search.
                        </Label>
                      ) : (
                        <Editor p={p} selected={selected} />
                      )}
                    </>
                  )}
                </Card>
              );
            })}
          </Section>
        </>
      )}
    </Page>
  );
}
function Editor({ p, selected }: { p: WebProviderView; selected: boolean }) {
  const { engine } = useAtlas();
  const secret = useSecret();
  const save = useSave();
  const provider = p.id;
  const connect = async () => {
    if (
      await save.run(
        async () =>
          answerOf(
            await engine.once("web_search.save_key", {
              provider,
              key: secret.key,
            }),
          ),
        secret.key,
      )
    )
      secret.clear();
  };
  return (
    <>
      {provider !== "free" && (
        <>
          {p.key_from === "environment" && (
            <Label size={14}>The Atlas server supplies this key.</Label>
          )}
          <KeyLink url={p.keys_page} />
          {secret.entry(p.key_from ? "Replace key" : "API key")}
          <Button
            title="Check key and use"
            busy={save.busy}
            primary
            disabled={save.disabled || !secret.key}
            onPress={() => void connect()}
          />
        </>
      )}
      {save.notice}
      {!selected && !secret.key && (provider === "free" || p.key_from) && (
        <Button
          title={"Use " + p.name}
          primary
          disabled={save.disabled}
          onPress={() =>
            void save.run(async () =>
              answerOf(await engine.once("web_search.choose", { provider })),
            )
          }
        />
      )}
      {p.key_from && !secret.key && (
        <Button
          title="Test saved key"
          disabled={save.disabled}
          onPress={() =>
            void save.run(async () =>
              answerOf(await engine.once("web_search.test_key", { provider })),
            )
          }
        />
      )}
      {p.key_from === "key_file" && (
        <Remove
          title="Remove key"
          disabled={save.disabled}
          press={() =>
            void save.run(async () =>
              answerOf(
                await engine.once("web_search.remove_key", { provider }),
              ),
            )
          }
        />
      )}
    </>
  );
}
