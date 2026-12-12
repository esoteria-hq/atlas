import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { openBrowserAsync } from "expo-web-browser";
import { Check, Plus } from "lucide-react-native";
import { View } from "react-native";
import type {
  McpAuth,
  McpConnectionView,
  McpStartResult,
  McpToolView,
} from "../../desktop/src/contract/generated";
import { answerOf } from "../src/engine";
import { authorizationURL } from "../src/connectors/settings";
import { useAtlas } from "../src/runtime";
import { useColors } from "../src/theme";
import { Filters, Load, Entry } from "../src/collections";
import { matches } from "../src/library";
import {
  Page,
  Label,
  Row,
  Field,
  Button,
  Card,
  Problem,
  Section,
} from "../src/ui";

function Tools({
  server,
  setup,
  done,
}: {
  server?: McpConnectionView;
  setup?: McpStartResult;
  done: () => void;
}) {
  const { engine, online } = useAtlas();
  const c = useColors();
  const tools = server?.tools ?? setup?.tools ?? [];
  const [selected, select] = useState<string[]>(
    () => server?.tools.filter((t) => t.enabled).map((t) => t.name) ?? [],
  );
  const [confirm, ask] = useState(false);
  const save = useMutation({
    mutationFn: async (action: "save" | "remove" | "refresh" | "cancel") => {
      if (server) {
        const connection_id = server.id;
        if (action === "remove")
          answerOf(await engine.once("mcp.remove", { connection_id }));
        if (action === "refresh")
          answerOf(await engine.once("mcp.refresh", { connection_id }));
        if (action === "save")
          answerOf(
            await engine.once("mcp.update", {
              connection_id,
              expected_revision: server.revision,
              selected_tools: selected,
            }),
          );
      } else if (setup) {
        const attempt_id = setup.attempt_id;
        if (action === "cancel")
          answerOf(await engine.once("mcp.cancel", { attempt_id }));
        else
          answerOf(
            await engine.once("mcp.connect", {
              attempt_id,
              selected_tools: selected,
            }),
          );
      }
    },
    onSuccess: done,
  });
  const toggle = (tool: McpToolView) =>
    select(
      selected.includes(tool.name)
        ? selected.filter((v) => v !== tool.name)
        : [...selected, tool.name],
    );
  return (
    <>
      {server && (
        <Card>
          <Label strong>{server.name}</Label>
          <Label selectable tone="secondary">
            {server.url}
          </Label>
          {!!server.problem && <Label tone="error">{server.problem}</Label>}
        </Card>
      )}
      <Section
        title={"Enabled tools · " + selected.length + " of " + tools.length}
      >
        <Label tone="muted">
          Choose only the tools you trust this server to provide.
        </Label>
        {tools.map((tool) => (
          <Row
            key={tool.name}
            title={tool.name}
            detail={tool.description}
            onPress={() => toggle(tool)}
            end={
              selected.includes(tool.name) ? (
                <Check color={c.ink} />
              ) : (
                <Plus color={c.muted} />
              )
            }
          />
        ))}
      </Section>
      <Problem error={save.error} />
      <Button
        title={server ? "Save tools" : "Connect tools"}
        primary
        busy={save.isPending}
        disabled={!online}
        onPress={() => save.mutate("save")}
      />
      {server && (
        <>
          <Button
            title="Refresh tools"
            disabled={!online || save.isPending}
            onPress={() => save.mutate("refresh")}
          />
          <Button
            title={confirm ? "Confirm disconnect" : "Disconnect"}
            destructive
            disabled={!online || save.isPending}
            onPress={() => (confirm ? save.mutate("remove") : ask(true))}
          />
        </>
      )}
      <Button
        title="Cancel"
        disabled={save.isPending}
        onPress={() => (server ? done() : save.mutate("cancel"))}
      />
    </>
  );
}

export default function Servers() {
  const { engine, online } = useAtlas();
  const client = useQueryClient();
  const [chosen, set] = useState<McpConnectionView>();
  const [setup, show] = useState<McpStartResult>();
  const [adding, add] = useState(false);
  const [name, title] = useState("");
  const [url, address] = useState("");
  const [auth, method] = useState<McpAuth>("oauth");
  const [token, paste] = useState("");
  const [preset, pick] = useState<string>();
  const [words, type] = useState("");
  const list = useQuery({
    queryKey: ["connections", "mcp"],
    enabled: online,
    queryFn: () => engine.request("mcp.list", {}),
  });
  const catalog = useQuery({
    queryKey: ["connections", "presets"],
    enabled: online,
    queryFn: () => engine.request("mcp.catalog", {}),
  });
  const begin = useMutation({
    mutationFn: async () => {
      if (!preset && !/^https:\/\//.test(url))
        throw new Error("Enter an HTTPS server address.");
      const result =
        setup ??
        answerOf(
          await engine.once("mcp.start", {
            name: name.trim(),
            auth,
            token: auth === "bearer" ? token.trim() : null,
            ...(preset ? { preset_id: preset } : { url: url.trim() }),
          }),
        );
      paste("");
      if (result.problem) throw new Error(result.problem);
      if (result.ready) return result;
      show(result);
      if (!setup && result.authorization_url && result.sign_in_host)
        await openBrowserAsync(
          authorizationURL(
            "custom_mcp",
            result.authorization_url,
            result.sign_in_host,
          ),
        );
      const status = await engine.request("mcp.status", {
        attempt_id: result.attempt_id,
      });
      if (status.problem) throw new Error(status.problem);
      return status;
    },
    onSuccess: show,
  });
  function done() {
    if (setup && !setup.ready && online)
      void engine
        .once("mcp.cancel", { attempt_id: setup.attempt_id })
        .catch(() => {});
    set(undefined);
    show(undefined);
    add(false);
    title("");
    address("");
    paste("");
    pick(undefined);
    method("oauth");
    begin.reset();
    void client.invalidateQueries({ queryKey: ["connections"] });
  }
  return (
    <Page back title="Custom tools">
      {chosen || setup?.ready ? (
        <Tools server={chosen} setup={setup} done={done} />
      ) : adding ? (
        <Card>
          <Label strong>Connect an MCP server</Label>
          <Field
            placeholder="Name"
            value={name}
            onChangeText={title}
            editable={!setup && !preset}
          />
          <Field
            placeholder="https://example.com/mcp"
            value={url}
            onChangeText={address}
            autoCorrect={false}
            autoCapitalize="none"
            editable={!setup && !preset}
          />
          {!preset && !setup && (
            <Filters
              items={{ oauth: "Sign in", bearer: "Token", anonymous: "No key" }}
              current={auth}
              onSelect={method}
            />
          )}
          {auth === "bearer" && (
            <Field
              value={token}
              onChangeText={paste}
              secureTextEntry
              autoCorrect={false}
              autoCapitalize="none"
              placeholder="Access token"
            />
          )}
          <Problem error={begin.error} />
          <Button
            title={setup ? "Check sign-in" : "Review tools"}
            busy={begin.isPending}
            primary
            disabled={
              !online ||
              !name.trim() ||
              (!preset && !url.trim()) ||
              (auth === "bearer" && !token.trim() && !setup)
            }
            onPress={() => begin.mutate()}
          />
          <Button title="Cancel" disabled={begin.isPending} onPress={done} />
        </Card>
      ) : (
        <>
          <Load read={list} />
          {list.data?.connections.map((s) => (
            <Entry
              key={s.id}
              title={s.name}
              detail={s.problem || s.tools.length + " tools"}
              onPress={() => set(s)}
            />
          ))}
          <Button
            title="Add a server"
            primary
            icon={Plus}
            onPress={() => add(true)}
          />
          <Field
            placeholder="Find a server"
            value={words}
            onChangeText={type}
          />
          <Load read={catalog} />
          <View>
            {catalog.data?.presets
              .filter((s) => matches(words, s.name, s.about))
              .map((s) => (
                <Entry
                  key={s.id}
                  title={s.name}
                  detail={s.about}
                  onPress={() => {
                    title(s.name);
                    address(s.url);
                    method(s.auth);
                    pick(s.id);
                    add(true);
                  }}
                />
              ))}
          </View>
        </>
      )}
    </Page>
  );
}
