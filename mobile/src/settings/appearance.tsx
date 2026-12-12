import {
  Pressable,
  StyleSheet,
  useColorScheme,
  useWindowDimensions,
  View,
} from "react-native";
import {
  ArrowUp,
  Check,
  Eclipse,
  Moon,
  Plus,
  Smartphone,
  Sun,
  type LucideIcon,
} from "lucide-react-native";
import { Orb } from "../brand";
import { palettes, useTheme, type Appearance } from "../theme";
import { Label } from "../ui";

const choices = [
  { id: "system", name: "System", icon: Smartphone },
  { id: "light", name: "Light", icon: Sun, description: "Bright white" },
  { id: "dark", name: "Dark", icon: Moon, description: "Soft charcoal" },
  {
    id: "obsidian",
    name: "Obsidian",
    icon: Eclipse,
    description: "Deep black",
  },
] as const satisfies readonly {
  id: Appearance;
  name: string;
  icon: LucideIcon;
  description?: string;
}[];

export function themeName(id: Appearance) {
  return choices.find((choice) => choice.id === id)!.name;
}

function MiniChat({ mode }: { mode: keyof typeof palettes }) {
  const c = palettes[mode];
  return (
    <View style={[styles.chat, { backgroundColor: c.bg }]}>
      <View style={styles.header}>
        <View style={{ gap: 3 }}>
          <View
            style={[
              styles.line,
              { width: 13, height: 1.5, backgroundColor: c.ink },
            ]}
          />
          <View
            style={[
              styles.line,
              { width: 8, height: 1.5, backgroundColor: c.ink },
            ]}
          />
        </View>
        <View
          style={[styles.line, { width: 27, backgroundColor: c.secondary }]}
        />
        <View
          style={{
            width: 12,
            height: 12,
            borderRadius: 6,
            backgroundColor: c.line,
          }}
        />
      </View>
      <View style={[styles.bubble, { backgroundColor: c.ink }]}>
        <View
          style={[
            styles.line,
            { width: "100%", backgroundColor: c.bg, opacity: 0.8 },
          ]}
        />
      </View>
      <View style={styles.reply}>
        <Orb size={18} monochrome={c.dark} />
        <View style={{ flex: 1, gap: 6 }}>
          <View
            style={[
              styles.line,
              { width: "93%", backgroundColor: c.secondary },
            ]}
          />
          <View
            style={[styles.line, { width: "66%", backgroundColor: c.muted }]}
          />
        </View>
      </View>
      <View
        style={[
          styles.composer,
          { borderColor: c.line, backgroundColor: c.surface },
        ]}
      >
        <Plus size={12} color={c.secondary} />
        <View style={[styles.send, { backgroundColor: c.ink }]}>
          <ArrowUp size={11} color={c.bg} />
        </View>
      </View>
    </View>
  );
}

function Preview({ mode }: { mode: Appearance }) {
  if (mode !== "system") return <MiniChat mode={mode} />;
  return (
    <View style={{ flex: 1, flexDirection: "row" }}>
      {(["light", "dark"] as const).map((tone) => (
        <View key={tone} style={{ flex: 1, overflow: "hidden" }}>
          <View
            style={{
              width: "200%",
              flex: 1,
              alignSelf: tone === "light" ? "flex-start" : "flex-end",
            }}
          >
            <MiniChat mode={tone} />
          </View>
        </View>
      ))}
    </View>
  );
}

export function AppearancePage() {
  const { appearance, change, colors: c } = useTheme();
  const scheme = useColorScheme();
  const { width, fontScale } = useWindowDimensions();
  const stacked = width < 300 * fontScale;
  return (
    <View accessibilityRole="radiogroup" style={styles.grid}>
      {choices.map((choice) => {
        const { id, icon: Icon, name } = choice;
        const selected = id === appearance;
        const detail =
          choice.id === "system"
            ? "iPhone · " + (scheme === "dark" ? "Dark" : "Light")
            : choice.description;
        return (
          <Pressable
            key={id}
            accessibilityRole="radio"
            accessibilityLabel={name}
            accessibilityHint={
              id === "system"
                ? "Follows the appearance of this iPhone."
                : detail
            }
            accessibilityState={{ checked: selected }}
            onPress={() => change(id)}
            style={({ pressed }) => [
              styles.choice,
              { width: stacked ? "100%" : "48%", opacity: pressed ? 0.72 : 1 },
              stacked && styles.wide,
            ]}
          >
            <View
              aria-hidden
              pointerEvents="none"
              style={[
                styles.outline,
                { borderColor: selected ? c.ink : "transparent" },
                stacked && styles.thumbnail,
              ]}
            >
              <View style={[styles.clip, { borderColor: c.line }]}>
                <Preview mode={id} />
              </View>
            </View>
            <View style={styles.caption}>
              <Icon color={c.secondary} size={18} strokeWidth={1.7} />
              <View style={{ flex: 1, gap: 2 }}>
                <Label strong>{name}</Label>
                <Label size={13} tone="muted">
                  {detail}
                </Label>
              </View>
              <View
                style={[
                  styles.selection,
                  {
                    backgroundColor: selected ? c.ink : c.bg,
                    borderColor: selected ? c.ink : c.muted,
                  },
                ]}
              >
                {selected && <Check size={13} strokeWidth={2.6} color={c.bg} />}
              </View>
            </View>
          </Pressable>
        );
      })}
    </View>
  );
}
const styles = StyleSheet.create({
  grid: {
    flexDirection: "row",
    flexWrap: "wrap",
    justifyContent: "space-between",
    rowGap: 24,
  },
  choice: { gap: 8 },
  wide: { flexDirection: "row", alignItems: "center", gap: 12 },
  outline: { borderWidth: 2, padding: 3, borderRadius: 22, aspectRatio: 0.94 },
  thumbnail: { width: "34%", maxWidth: 132 },
  clip: { flex: 1, borderRadius: 17, borderWidth: 1, overflow: "hidden" },
  chat: { flex: 1, justifyContent: "space-between", padding: "8%" },
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  line: { height: 4, borderRadius: 4 },
  bubble: {
    paddingHorizontal: 10,
    paddingVertical: 8,
    width: "57%",
    borderRadius: 11,
    borderBottomRightRadius: 3,
    alignSelf: "flex-end",
  },
  reply: { flexDirection: "row", gap: 7, alignItems: "center" },
  composer: {
    borderRadius: 12,
    borderWidth: 1,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    padding: 3,
    paddingLeft: 6,
  },
  send: {
    width: 16,
    height: 16,
    borderRadius: 8,
    alignItems: "center",
    justifyContent: "center",
  },
  caption: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    paddingHorizontal: 5,
    flexGrow: 1,
    flexShrink: 1,
  },
  selection: {
    width: 19,
    height: 19,
    borderWidth: 1,
    borderRadius: 10,
    alignItems: "center",
    justifyContent: "center",
  },
});
