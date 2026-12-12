import { useState, type ReactNode } from "react";
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  RefreshControl,
  ScrollView,
  Text,
  TextInput,
  View,
  useWindowDimensions,
  type TextProps,
  type TextInputProps,
  type ViewStyle,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { router } from "expo-router";
import {
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  ChevronUp,
  type LucideIcon,
} from "lucide-react-native";
import { iconButton, type IconVariant } from "./icon-button";
import { Orb } from "./brand";
import { useColors } from "./theme";

type Tone = "ink" | "muted" | "secondary" | "error";
export function Label({
  tone = "ink",
  size = 16,
  strong = false,
  style,
  ...rest
}: TextProps & { tone?: Tone; size?: number; strong?: boolean }) {
  const c = useColors();
  return (
    <Text
      {...rest}
      style={[
        {
          color: c[tone],
          fontSize: size,
          letterSpacing: size >= 20 ? -0.02 * size : -0.16,
          fontVariant: ["tabular-nums"],
          fontFamily: strong
            ? size >= 20
              ? "AtlasMedium"
              : "AtlasBold"
            : "AtlasRegular",
          lineHeight: Math.ceil(size * 1.35),
        },
        style,
      ]}
    />
  );
}
export function Button({
  title,
  onPress,
  primary = false,
  disabled = false,
  busy = false,
  icon: Icon,
  destructive = false,
  style,
}: {
  title: string;
  onPress: () => void;
  primary?: boolean;
  disabled?: boolean;
  busy?: boolean;
  icon?: LucideIcon;
  destructive?: boolean;
  style?: ViewStyle;
}) {
  const c = useColors();
  const color = destructive ? c.error : primary ? c.bg : c.secondary;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={title}
      disabled={disabled || busy}
      onPress={onPress}
      style={({ pressed }) => [
        {
          minHeight: 44,
          flexDirection: "row",
          alignItems: "center",
          justifyContent: "center",
          gap: 6,
          paddingHorizontal: 12,
          paddingVertical: 9,
          borderRadius: 28,
          borderWidth: 1,
          borderColor: primary ? c.ink : c.line,
          backgroundColor: primary ? c.ink : c.bg,
          opacity: disabled || busy ? 0.45 : pressed ? 0.7 : 1,
        },
        style,
      ]}
    >
      {busy ? (
        <ActivityIndicator color={color} />
      ) : Icon ? (
        <Icon color={color} size={16} strokeWidth={1.8} />
      ) : null}
      <Label
        size={15}
        style={{
          color,
          textAlign: "center",
          flexShrink: 1,
          fontFamily: primary ? "AtlasBold" : "AtlasMedium",
        }}
      >
        {title}
      </Label>
    </Pressable>
  );
}
export function IconButton({
  label,
  icon: Icon,
  variant = "toolbar",
  selected,
  onPress,
  disabled = false,
}: {
  label: string;
  icon: LucideIcon;
  variant?: IconVariant;
  selected?: boolean;
  onPress: () => void;
  disabled?: boolean;
}) {
  const c = useColors();
  const { target, size, tone } = iconButton(variant, selected);
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      aria-selected={selected}
      onPress={onPress}
      disabled={disabled}
      style={({ pressed }) => ({
        ...target,
        alignItems: "center",
        justifyContent: "center",
        opacity: disabled ? 0.4 : pressed ? 0.65 : 1,
      })}
    >
      <Icon
        size={size}
        color={c[tone]}
        strokeWidth={variant === "toolbar" ? 1.7 : 1.9}
      />
    </Pressable>
  );
}
export function Field({ style, ...props }: TextInputProps) {
  const c = useColors();
  return (
    <TextInput
      placeholderTextColor={c.muted}
      selectionColor={c.muted}
      {...props}
      style={[
        {
          minWidth: 0,
          minHeight: 48,
          paddingHorizontal: 14,
          paddingVertical: 12,
          fontFamily: "AtlasRegular",
          fontSize: 16,
          color: c.ink,
          borderWidth: 1,
          borderColor: c.line,
          borderRadius: 14,
        },
        style,
      ]}
    />
  );
}
export function Card({
  children,
  style,
}: {
  children: ReactNode;
  style?: ViewStyle;
}) {
  const c = useColors();
  return (
    <View
      style={[
        {
          backgroundColor: c.surface,
          borderWidth: 1,
          borderColor: c.line,
          borderRadius: 16,
          padding: 16,
          gap: 12,
        },
        style,
      ]}
    >
      {children}
    </View>
  );
}
export function Disclosure() {
  const c = useColors();
  return <ChevronRight size={15} strokeWidth={1.7} color={c.muted} />;
}
export function Row({
  title,
  detail,
  icon: Icon,
  mark,
  accessibilityLabel,
  unread,
  entry = false,
  onPress,
  end,
}: {
  title: string;
  detail?: string;
  icon?: LucideIcon;
  mark?: ReactNode;
  accessibilityLabel?: string;
  unread?: boolean;
  entry?: boolean;
  onPress?: () => void;
  end?: ReactNode;
}) {
  const c = useColors();
  const style: ViewStyle = {
    minHeight: 48,
    paddingVertical: entry ? 12 : 9,
    borderBottomWidth: entry ? 1 : 0,
    borderBottomColor: c.line,
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
  };
  const content = (
    <>
      {mark ??
        (Icon && <Icon color={c.secondary} size={18} strokeWidth={1.7} />)}
      <View style={{ flex: 1, gap: 2 }}>
        <Label numberOfLines={entry ? 2 : undefined} strong={unread}>
          {title}
        </Label>
        {!!detail && (
          <Label size={14} tone="muted" numberOfLines={entry ? 2 : undefined}>
            {detail}
          </Label>
        )}
      </View>
      {end ?? (onPress ? <Disclosure /> : null)}
    </>
  );
  if (!onPress) return <View style={style}>{content}</View>;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      onPress={onPress}
      style={({ pressed }) => [style, { opacity: pressed ? 0.6 : 1 }]}
    >
      {content}
    </Pressable>
  );
}
export function Section({
  title,
  children,
}: {
  title: string;
  children?: ReactNode;
}) {
  return (
    <View style={{ marginTop: 6, gap: 8 }}>
      <Label accessibilityRole="header" strong size={15}>
        {title}
      </Label>
      {children}
    </View>
  );
}
export function Capsule({
  title,
  children,
  controls,
  onPress,
}: {
  title: string;
  children?: ReactNode;
  controls?: ReactNode;
  onPress?: () => void;
}) {
  const [open, setOpen] = useState(true);
  const Arrow = children ? (open ? ChevronUp : ChevronDown) : ChevronRight;
  return (
    <View style={{ gap: 8 }}>
      <View
        style={{
          alignSelf: "center",
          flexDirection: "row",
          alignItems: "center",
          backgroundColor: "#09090D",
          borderWidth: 1,
          borderColor: "#323138",
          borderRadius: 32,
          maxWidth: "100%",
        }}
      >
        <Pressable
          disabled={!onPress && !children}
          accessibilityRole="button"
          accessibilityState={children ? { expanded: open } : undefined}
          onPress={onPress ?? (() => setOpen(!open))}
          style={{
            flexShrink: 1,
            flexDirection: "row",
            alignItems: "center",
            minHeight: 44,
            gap: 7,
            paddingLeft: 11,
            paddingRight: 14,
          }}
        >
          <Orb size={24} monochrome />
          <Label
            style={{
              color: "#EDEBF0",
              flexShrink: 1,
              fontFamily: "AtlasMedium",
            }}
            size={14}
          >
            {title}
          </Label>
          {(children || onPress) && <Arrow color="#C9C6D0" size={16} />}
        </Pressable>
        {controls}
      </View>
      {open && children}
    </View>
  );
}
export function usePageInset() {
  return useWindowDimensions().width < 370 ? 16 : 20;
}
export function Page({
  title,
  back = false,
  right,
  children,
  footer,
  refresh,
  refreshing = false,
  scroll = true,
}: {
  title: string | ReactNode;
  back?: boolean;
  right?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  refresh?: () => void;
  refreshing?: boolean;
  scroll?: boolean;
}) {
  const c = useColors();
  const inset = usePageInset();
  return (
    <SafeAreaView
      style={{ flex: 1, backgroundColor: c.bg }}
      edges={back ? ["top", "bottom"] : ["top"]}
    >
      <KeyboardAvoidingView
        style={{ flex: 1 }}
        behavior={Platform.OS === "ios" ? "padding" : undefined}
      >
        <View
          style={{
            minHeight: 54,
            paddingHorizontal: 10,
            flexDirection: "row",
            alignItems: "center",
          }}
        >
          {back && (
            <IconButton
              label="Back"
              icon={ChevronLeft}
              onPress={() =>
                router.canGoBack() ? router.back() : router.replace("/")
              }
            />
          )}
          <View style={{ flex: 1, paddingLeft: back ? 0 : inset - 10 }}>
            {typeof title === "string" ? (
              <Label
                accessibilityRole="header"
                numberOfLines={1}
                size={back ? 17 : 24}
                strong
                style={{ textAlign: back ? "center" : "left" }}
              >
                {title}
              </Label>
            ) : (
              title
            )}
          </View>
          {right ?? (back ? <View style={{ width: 44 }} /> : null)}
        </View>
        {scroll ? (
          <ScrollView
            keyboardShouldPersistTaps="handled"
            keyboardDismissMode="interactive"
            refreshControl={
              refresh ? (
                <RefreshControl refreshing={refreshing} onRefresh={refresh} />
              ) : undefined
            }
            contentContainerStyle={{
              paddingHorizontal: inset,
              paddingTop: 12,
              paddingBottom: 20,
              gap: 14,
              flexGrow: 1,
            }}
          >
            {children}
          </ScrollView>
        ) : (
          children
        )}
        {!!footer && (
          <View
            style={{
              paddingHorizontal: 16,
              paddingVertical: 9,
              gap: 8,
              borderTopWidth: 1,
              borderColor: c.line,
            }}
          >
            {footer}
          </View>
        )}
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}
export function Problem({
  error,
  retry,
}: {
  error: unknown;
  retry?: () => void;
}) {
  if (!error) return null;
  return (
    <View style={{ gap: 10 }}>
      <Label accessibilityRole="alert" tone="error">
        {error instanceof Error ? error.message : "Unable to load this page."}
      </Label>
      {retry && <Button title="Try again" onPress={retry} />}
    </View>
  );
}
