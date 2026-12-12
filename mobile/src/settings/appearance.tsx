import { useRef, useState, type ComponentRef } from "react";
import {
  Modal,
  Pressable,
  ScrollView,
  StyleSheet,
  useWindowDimensions,
  View,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import {
  Check,
  ChevronsUpDown,
  Eclipse,
  Moon,
  Smartphone,
  Sun,
  SunMoon,
  type LucideIcon,
} from "lucide-react-native";
import { useSheetVisibility } from "../privacy";
import { useTheme, type Appearance } from "../theme";
import { Label, usePageInset } from "../ui";

const choices = [
  { id: "system", name: "System", icon: Smartphone },
  { id: "light", name: "Light", icon: Sun },
  { id: "dark", name: "Dark", icon: Moon },
  { id: "obsidian", name: "Obsidian", icon: Eclipse },
] as const satisfies readonly {
  id: Appearance;
  name: string;
  icon: LucideIcon;
}[];

export function AppearanceButton() {
  const { appearance, change, colors: c } = useTheme();
  const current = choices.find(({ id }) => id === appearance)!.name;
  const anchor = useRef<ComponentRef<typeof Pressable>>(null);
  const [top, setTop] = useState<number>();
  const { height, fontScale } = useWindowDimensions();
  const inset = usePageInset();
  const safe = useSafeAreaInsets();
  const visible = useSheetVisibility() === "visible" && top !== undefined;
  const close = () => setTop(undefined);
  return (
    <>
      <Pressable
        ref={anchor}
        accessibilityRole="button"
        accessibilityLabel={"Appearance, " + current}
        aria-expanded={visible}
        onPress={() =>
          anchor.current?.measureInWindow((_, y, __, h) =>
            setTop(Math.max(safe.top, y + h)),
          )
        }
        style={({ pressed }) => [styles.row, { opacity: pressed ? 0.6 : 1 }]}
      >
        <SunMoon color={c.secondary} size={18} strokeWidth={1.7} />
        <View style={styles.labels}>
          <Label>Appearance</Label>
          <View style={styles.value}>
            <Label tone="muted" size={15} style={{ flexShrink: 1 }}>
              {current}
            </Label>
            <ChevronsUpDown size={16} color={c.muted} strokeWidth={1.8} />
          </View>
        </View>
      </Pressable>
      {visible && (
        <Modal transparent animationType="fade" onRequestClose={close}>
          <Pressable
            accessibilityLabel="Dismiss appearance menu"
            accessibilityRole="button"
            style={styles.backdrop}
            onPress={close}
          />
          <View
            accessibilityRole="radiogroup"
            accessibilityLabel="Appearance"
            onAccessibilityEscape={close}
            style={[
              styles.menu,
              {
                top,
                right: inset,
                width: 210 * Math.max(1, fontScale),
                maxWidth: "90%",
                maxHeight: height - top - safe.bottom - 8,
                backgroundColor: c.surface,
                borderColor: c.line,
              },
            ]}
          >
            <ScrollView bounces={false}>
              {choices.map(({ id, name, icon: Icon }) => {
                const selected = id === appearance;
                return (
                  <Pressable
                    key={id}
                    accessibilityRole="radio"
                    accessibilityLabel={name}
                    accessibilityHint={
                      id === "system"
                        ? "Follows your iPhone appearance."
                        : undefined
                    }
                    aria-checked={selected}
                    onPress={() => {
                      close();
                      if (!selected) change(id);
                    }}
                    style={({ pressed }) => [
                      styles.option,
                      pressed && { backgroundColor: c.fill },
                    ]}
                  >
                    <Icon color={c.secondary} size={18} strokeWidth={1.7} />
                    <Label style={{ flex: 1 }}>{name}</Label>
                    {selected && (
                      <Check size={17} strokeWidth={2.2} color={c.ink} />
                    )}
                  </Pressable>
                );
              })}
            </ScrollView>
          </View>
        </Modal>
      )}
    </>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    minHeight: 48,
    paddingVertical: 9,
  },
  labels: {
    flex: 1,
    flexDirection: "row",
    flexWrap: "wrap",
    alignItems: "center",
    justifyContent: "space-between",
    columnGap: 8,
  },
  value: { flexDirection: "row", alignItems: "center", gap: 4 },
  backdrop: { ...StyleSheet.absoluteFill, backgroundColor: "rgba(0,0,0,0.12)" },
  menu: {
    position: "absolute",
    borderWidth: StyleSheet.hairlineWidth,
    borderRadius: 20,
    padding: 5,
    boxShadow: "0 6px 26px rgba(0,0,0,0.16)",
  },
  option: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    paddingHorizontal: 12,
    paddingVertical: 9,
    minHeight: 46,
    borderRadius: 14,
  },
});
