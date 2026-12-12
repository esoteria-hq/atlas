import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { router, useLocalSearchParams } from "expo-router";
import Svg, { Path } from "react-native-svg";
import { logoOf } from "../../desktop/src/renderer/app/connectors/connector-logos";
import { useColors } from "../src/theme";
import { View } from "react-native";
import { Blocks, CheckCircle, AlertCircle } from "lucide-react-native";
import { Page, Field, Label, Row, Card } from "../src/ui";
import { Filters, Entry, Load } from "../src/collections";
import { useAtlas } from "../src/runtime";
import { matches } from "../src/library";
import { Setup } from "../src/connectors/setup";

export default function Connectors() {
  const colors = useColors();
  const { id } = useLocalSearchParams<{ id?: string }>();
  const { engine, online } = useAtlas();
  const [words, type] = useState("");
  const [group, select] = useState<"all" | "connected" | "attention">("all");
  const read = useQuery({
    queryKey: ["connections", "catalog"],
    enabled: online,
    staleTime: 0,
    queryFn: async () =>
      (await engine.request("connector.list", {})).connectors,
  });
  const active = read.data?.find((c) => c.id === id);
  const list = read.data
    ?.filter(
      (c) =>
        (c.connections.length || c.offered || ("own_app" in c && c.own_app)) &&
        matches(
          words,
          c.name,
          c.what,
          c.shelf,
          ...c.connections.map((each) => each.address),
        ) &&
        (group === "all" ||
          (group === "connected"
            ? c.connections.length
            : c.connections.some((a) => a.problem))),
    )
    .sort(
      (a, b) => Number(!!b.connections.length) - Number(!!a.connections.length),
    );
  return (
    <Page
      back
      title={active?.name || "Connected apps"}
      refresh={online ? () => void read.refetch() : undefined}
      refreshing={read.isRefetching}
    >
      <Load read={read} />
      {id ? (
        active ? (
          <Setup connector={active} />
        ) : (
          !read.isLoading && <Label>Atlas couldn’t load this app.</Label>
        )
      ) : (
        <>
          <Field
            placeholder="Find an app"
            value={words}
            onChangeText={type}
            clearButtonMode="while-editing"
          />
          <Filters
            items={{
              all: "All apps",
              connected: "Connected",
              attention: "Needs attention",
            }}
            current={group}
            onSelect={select}
          />
          {!words && group === "all" && (
            <Card style={{ paddingVertical: 4 }}>
              <Row
                icon={Blocks}
                title="Custom tools"
                detail="Connect an MCP server"
                onPress={() => router.push("/tools")}
              />
            </Card>
          )}
          {list?.length === 0 && (
            <Label tone="muted">No apps match this filter.</Label>
          )}
          <View>
            {list?.map((c) => (
              <Entry
                key={c.id}
                title={c.name}
                mark={
                  logoOf(c.id) && (
                    <Svg width={21} height={21} viewBox="0 0 24 24">
                      <Path d={logoOf(c.id)!.d} fill={colors.ink} />
                    </Svg>
                  )
                }
                icon={
                  c.connections.some((a) => a.problem)
                    ? AlertCircle
                    : c.connections.length
                      ? CheckCircle
                      : Blocks
                }
                detail={
                  c.connections
                    .map((a) => a.problem || a.address || a.name || "Connected")
                    .join(" · ") || c.what
                }
                onPress={() =>
                  router.push({ pathname: "/connectors", params: { id: c.id } })
                }
              />
            ))}
          </View>
        </>
      )}
    </Page>
  );
}
