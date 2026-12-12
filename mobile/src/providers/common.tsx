import { useCallback, useEffect, useRef, useState } from "react";
import { AppState, Linking, View } from "react-native";
import { useFocusEffect } from "expo-router";
import { useQueryClient } from "@tanstack/react-query";
import { Check, ExternalLink } from "lucide-react-native";
import { useAtlas } from "../runtime";
import { Button, Card, Field, Label, Row } from "../ui";
import { useColors } from "../theme";
import { messageFor } from "./status";

export function useSecret() {
  const [key, set] = useState("");
  useFocusEffect(useCallback(() => () => set(""), []));
  useEffect(() => {
    const listener = AppState.addEventListener("change", (state) => {
      if (state !== "active") set("");
    });
    return () => listener.remove();
  }, []);
  return {
    key: key.trim(),
    clear: () => set(""),
    entry: (placeholder = "API key") => (
      <Field
        secureTextEntry
        autoCapitalize="none"
        autoCorrect={false}
        autoComplete="off"
        textContentType="none"
        accessibilityLabel={placeholder}
        placeholder={placeholder}
        value={key}
        onChangeText={set}
      />
    ),
  };
}

type Checked = { works: boolean; said: string };
export function useSave() {
  const { online } = useAtlas();
  const client = useQueryClient();
  const lock = useRef(false);
  const [busy, set] = useState(false);
  const [result, report] = useState<Checked>();
  const run = async (
    action: () => Promise<unknown>,
    secret = "",
    success = "Saved.",
  ) => {
    if (!online || lock.current) return false;
    lock.current = true;
    set(true);
    report(undefined);
    try {
      const value = await action();
      const status =
        value &&
        typeof value === "object" &&
        "works" in value &&
        "said" in value
          ? {
              works: value.works === true,
              said: messageFor(value.said, secret),
            }
          : { works: true, said: success };
      report(status);
      if (status.works) await client.invalidateQueries({ queryKey: ["model"] });
      return status.works;
    } catch (error) {
      report({ works: false, said: messageFor(error, secret) });
      return false;
    } finally {
      lock.current = false;
      set(false);
    }
  };
  return {
    busy,
    disabled: busy || !online,
    run,
    notice: result ? (
      <Label
        accessibilityLiveRegion="polite"
        size={14}
        tone={result.works ? "secondary" : "error"}
      >
        {result.said}
      </Label>
    ) : null,
  };
}

export function Remove({
  title,
  press,
  disabled,
}: {
  title: string;
  press: () => void;
  disabled: boolean;
}) {
  const [open, show] = useState(false);
  return open ? (
    <Card>
      <Label strong>{title}?</Label>
      <Label tone="muted" size={14}>
        This affects all devices using this Atlas profile.
      </Label>
      <View style={{ flexDirection: "row", gap: 8 }}>
        <Button
          title="Cancel"
          disabled={disabled}
          onPress={() => show(false)}
          style={{ flex: 1 }}
        />
        <Button
          title="Confirm"
          destructive
          disabled={disabled}
          onPress={() => {
            show(false);
            press();
          }}
          style={{ flex: 1 }}
        />
      </View>
    </Card>
  ) : (
    <Button
      destructive
      title={title}
      disabled={disabled}
      onPress={() => show(true)}
    />
  );
}

export function Choose<T extends string>({
  label,
  value,
  options,
  select,
  disabled = false,
}: {
  label: string;
  value: string;
  options: readonly T[];
  select: (value: T) => void;
  disabled?: boolean;
}) {
  const c = useColors();
  const [open, show] = useState(false);
  const [search, filter] = useState("");
  return (
    <View>
      <Row
        title={label}
        detail={value || "Select"}
        onPress={!disabled ? () => show(!open) : undefined}
      />
      {open && (
        <Card>
          {options.length > 12 && (
            <Field
              value={search}
              onChangeText={filter}
              placeholder="Find a model"
              autoCapitalize="none"
            />
          )}
          {[...new Set(options)]
            .filter((item) => item.toLowerCase().includes(search.toLowerCase()))
            .map((item) => (
              <Row
                key={item}
                title={item}
                end={
                  value === item ? <Check size={18} color={c.ink} /> : undefined
                }
                onPress={
                  !disabled
                    ? () => {
                        select(item);
                        show(false);
                        filter("");
                      }
                    : undefined
                }
              />
            ))}
        </Card>
      )}
    </View>
  );
}

export function KeyLink({ url }: { url?: string | null }) {
  const [error, set] = useState(false);
  if (!url || !/^https:\/\//i.test(url)) return null;
  return (
    <Row
      title="Get an API key"
      icon={ExternalLink}
      detail={error ? "Couldn’t open this page." : undefined}
      onPress={() => void Linking.openURL(url).catch(() => set(true))}
    />
  );
}
