import { useState } from "react";
import { Pressable, useWindowDimensions, View } from "react-native";
import {
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  ChevronUp,
} from "lucide-react-native";
import type { Meeting } from "../../../desktop/src/contract/generated";
import { IconButton, Label } from "../ui";
import { useColors } from "../theme";
import { dateLabel, dayKey, monthLabel, onDay, shift } from "./time";

export function Week({
  day,
  change,
  events = [],
}: {
  day: Date;
  change: (value: Date) => void;
  events?: Meeting[];
}) {
  const c = useColors();
  const { width, fontScale } = useWindowDimensions();
  const [month, expand] = useState(false);
  const first = new Date(day.getFullYear(), day.getMonth(), 1);
  const anchor = month ? first : day;
  const start = shift(anchor, -((anchor.getDay() + 6) % 7));
  const weeks = month
    ? Math.ceil(
        (((first.getDay() + 6) % 7) +
          new Date(day.getFullYear(), day.getMonth() + 1, 0).getDate()) /
          7,
      )
    : 1;
  const step = (direction: number) =>
    change(
      month
        ? new Date(day.getFullYear(), day.getMonth() + direction, 1)
        : shift(day, direction * 7),
    );
  const Arrow = month ? ChevronUp : ChevronDown;
  const today = new Date();
  return (
    <View style={{ gap: 4 }}>
      <View style={{ flexDirection: "row", alignItems: "center" }}>
        <Pressable
          onPress={() => expand(!month)}
          accessibilityRole="button"
          accessibilityState={{ expanded: month }}
          style={{
            flexDirection: "row",
            alignItems: "center",
            minHeight: 44,
            gap: 6,
            flex: 1,
          }}
        >
          <Label strong size={17} style={{ flexShrink: 1 }}>
            {monthLabel(day, width / Math.max(1, fontScale))}
          </Label>
          <Arrow size={14} color={c.muted} />
        </Pressable>
        <Pressable
          accessibilityRole="button"
          onPress={() => change(today)}
          style={{
            minHeight: 44,
            justifyContent: "center",
            paddingHorizontal: 6,
          }}
        >
          <Label size={14} strong>
            Today
          </Label>
        </Pressable>
        <IconButton
          variant="secondary"
          label={month ? "Previous month" : "Previous week"}
          icon={ChevronLeft}
          onPress={() => step(-1)}
        />
        <IconButton
          variant="secondary"
          label={month ? "Next month" : "Next week"}
          icon={ChevronRight}
          onPress={() => step(1)}
        />
      </View>
      <View style={{ flexDirection: "row" }}>
        {Array.from({ length: 7 }, (_, i) => (
          <Label
            key={i}
            size={12}
            tone="muted"
            style={{ flex: 1, textAlign: "center" }}
          >
            {shift(start, i).toLocaleDateString(undefined, {
              weekday: "short",
            })}
          </Label>
        ))}
      </View>
      {Array.from({ length: weeks }, (_, w) => (
        <View key={w} style={{ flexDirection: "row" }}>
          {Array.from({ length: 7 }, (_, i) => {
            const date = shift(start, w * 7 + i);
            const selected = dayKey(day) === dayKey(date);
            const active = dayKey(today) === dayKey(date);
            const count = events.filter((m) => onDay(m, date)).length;
            return (
              <Pressable
                key={i}
                accessibilityRole="button"
                accessibilityState={{ selected }}
                accessibilityLabel={
                  dateLabel(date) + (count ? `, ${count} events` : "")
                }
                onPress={() => {
                  change(date);
                  expand(false);
                }}
                style={{
                  flex: 1,
                  alignItems: "center",
                  minHeight: 46,
                  justifyContent: "center",
                  gap: 3,
                }}
              >
                <View
                  style={{
                    width: 35,
                    height: 35,
                    borderRadius: 18,
                    justifyContent: "center",
                    alignItems: "center",
                    backgroundColor: selected ? c.ink : active ? c.fill : c.bg,
                  }}
                >
                  <Label
                    strong={active || selected}
                    style={{
                      color: selected
                        ? c.bg
                        : month && date.getMonth() !== day.getMonth()
                          ? c.muted
                          : c.ink,
                    }}
                  >
                    {date.getDate()}
                  </Label>
                </View>
                <View
                  style={{
                    width: 4,
                    height: 4,
                    borderRadius: 2,
                    backgroundColor: count ? c.ink : "transparent",
                  }}
                />
              </Pressable>
            );
          })}
        </View>
      ))}
    </View>
  );
}
