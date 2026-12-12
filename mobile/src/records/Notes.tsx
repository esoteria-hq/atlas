import { Text, View } from "react-native";
import { ActivityIndicator } from "react-native";
import { useQuery } from "@tanstack/react-query";
import type { PageSection } from "../../../desktop/src/contract/generated";
import { Label, Page, Problem, Section } from "../ui";
import { useAtlas } from "../runtime";
import { segments } from "./model";
import { openRecord } from "./shared";

export function Source({ path }: { path: string }) {
  const { engine, online } = useAtlas();
  const read = useQuery({
    queryKey: ["rolodex", "source", path],
    enabled: online,
    queryFn: () => engine.request("rolodex.source", { path }),
  });
  return (
    <Page title="Source note" back>
      {read.isLoading && <ActivityIndicator />}
      <Problem error={read.error} retry={() => void read.refetch()} />
      <Label size={14} tone="muted" selectable>
        {path}
      </Label>
      {read.data && (
        <Note
          markdown={
            read.data.text || "This source note is no longer available."
          }
        />
      )}
    </Page>
  );
}

export function isTouch({ heading }: PageSection) {
  return /^(touches|what happened|history|timeline|meetings)/i.test(
    heading.trim(),
  );
}

export function Note({
  markdown,
  names,
}: {
  markdown: string;
  names?: Map<string, string>;
}) {
  return (
    <View style={{ gap: 9 }}>
      {markdown
        .trim()
        .split(/\n\s*\n/)
        .map((text, index) => {
          const heading = /^#{1,6}\s+/.test(text);
          const words = text
            .replace(/^#{1,6}\s+/, "")
            .replace(/^[-*] /gm, "• ")
            .replace(/\*\*([^*]+)\*\*/g, "$1");
          return (
            <Label key={index} selectable strong={heading}>
              {segments(words, names).map(({ path, text }, i) =>
                path ? (
                  <Text
                    key={i}
                    accessibilityRole="link"
                    style={{ textDecorationLine: "underline" }}
                    onPress={() => openRecord(path)}
                  >
                    {text}
                  </Text>
                ) : (
                  text
                ),
              )}
            </Label>
          );
        })}
    </View>
  );
}

export function Sections({
  items,
  names,
}: {
  items: PageSection[];
  names: Map<string, string>;
}) {
  return (
    <>
      {items.map((s, i) => (
        <Section key={i} title={s.heading}>
          <Note markdown={s.markdown} names={names} />
        </Section>
      ))}
    </>
  );
}
