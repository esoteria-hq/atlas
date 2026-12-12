import { useMemo } from "react";
import { ScrollView, Text, View, Linking, Alert } from "react-native";
import { Lexer, type Token } from "marked";
import { Label } from "./ui";
import { useColors } from "./theme";

function follow(url: string) {
  if (!/^https:\/\//i.test(url)) return;
  void Linking.openURL(url).catch(() =>
    Alert.alert("Couldn’t open this page."),
  );
}
function inline(tokens: Token[]): React.ReactNode {
  return tokens.map((t, i) => {
    const body: React.ReactNode =
      "tokens" in t && t.tokens
        ? inline(t.tokens)
        : "text" in t
          ? t.text
          : t.raw;
    switch (t.type) {
      case "br":
        return "\n";
      case "strong":
        return (
          <Text key={i} style={{ fontFamily: "AtlasBold" }}>
            {body}
          </Text>
        );
      case "em":
        return (
          <Text key={i} style={{ fontStyle: "italic" }}>
            {body}
          </Text>
        );
      case "codespan":
        return (
          <Text key={i} style={{ fontFamily: "AtlasMedium" }}>
            {body}
          </Text>
        );
      case "del":
        return (
          <Text key={i} style={{ textDecorationLine: "line-through" }}>
            {body}
          </Text>
        );
      case "link":
        return /^https:\/\//i.test(t.href) ? (
          <Text
            key={i}
            accessibilityRole="link"
            style={{ textDecorationLine: "underline" }}
            onPress={() => follow(t.href)}
          >
            {body}
          </Text>
        ) : (
          body
        );
      default:
        return body;
    }
  });
}
function Blocks({ tokens }: { tokens: Token[] }) {
  const c = useColors();
  return (
    <View style={{ gap: 10 }}>
      {tokens.map((t, i) => {
        switch (t.type) {
          case "space":
            return null;
          case "heading":
            return (
              <Label
                key={i}
                selectable
                accessibilityRole="header"
                size={t.depth === 1 ? 20 : 18}
                strong
                style={{ marginTop: i ? 6 : 0 }}
              >
                {inline(t.tokens ?? [])}
              </Label>
            );
          case "hr":
            return (
              <View key={i} style={{ height: 1, backgroundColor: c.line }} />
            );
          case "code":
            return (
              <ScrollView
                key={i}
                horizontal
                style={{ borderRadius: 10, backgroundColor: c.fill }}
              >
                <Label
                  selectable
                  size={14}
                  style={{ fontFamily: "AtlasMedium", padding: 12 }}
                >
                  {t.text}
                </Label>
              </ScrollView>
            );
          case "blockquote":
            return (
              <View
                key={i}
                style={{
                  borderLeftWidth: 2,
                  borderColor: c.muted,
                  paddingLeft: 12,
                }}
              >
                <Blocks tokens={t.tokens ?? []} />
              </View>
            );
          case "list":
            return (
              <View key={i} style={{ gap: 9 }}>
                {t.items.map((row: { tokens: Token[] }, n: number) => (
                  <View key={n} style={{ flexDirection: "row", gap: 9 }}>
                    <Label>{t.ordered ? Number(t.start) + n + "." : "•"}</Label>
                    <View style={{ flex: 1 }}>
                      <Blocks tokens={row.tokens} />
                    </View>
                  </View>
                ))}
              </View>
            );
          case "table":
            return (
              <ScrollView key={i} horizontal>
                <View>
                  {[t.header, ...t.rows].map((row, n) => (
                    <View
                      key={n}
                      style={{
                        flexDirection: "row",
                        backgroundColor: n % 2 ? c.bg : c.fill,
                      }}
                    >
                      {row.map((cell: { tokens: Token[] }, j: number) => (
                        <Label
                          selectable
                          size={14}
                          strong={n === 0}
                          style={{ width: 138, padding: 8 }}
                          key={j}
                        >
                          {inline(cell.tokens)}
                        </Label>
                      ))}
                    </View>
                  ))}
                </View>
              </ScrollView>
            );
          default:
            return (
              <Label selectable key={i} size={17} style={{ lineHeight: 25 }}>
                {"tokens" in t && t.tokens ? inline(t.tokens) : t.raw}
              </Label>
            );
        }
      })}
    </View>
  );
}
export function Reading({ text }: { text: string }) {
  const tokens = useMemo(() => {
    try {
      return Lexer.lex(text);
    } catch {
      return null;
    }
  }, [text]);
  return tokens ? <Blocks tokens={tokens} /> : <Label selectable>{text}</Label>;
}
