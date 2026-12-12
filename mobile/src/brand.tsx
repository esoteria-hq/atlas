import { memo, useEffect, useState } from "react";
import {
  AccessibilityInfo,
  Animated,
  Easing,
  Platform,
  View,
} from "react-native";
import Constants from "expo-constants";
import Svg, { Circle, SvgXml } from "react-native-svg";
import {
  orbDots,
  type AtlasOrbState,
} from "../../desktop/src/renderer/components/orb/atlas-orb";
import { useColors } from "./theme";

export function Lockup({ width = 80 }: { width?: number }) {
  const c = useColors();
  const xml = Constants.expoConfig?.extra?.[c.dark ? "darkLogo" : "lightLogo"];
  return (
    <View accessible accessibilityLabel="Atlas">
      <SvgXml xml={xml} width={width} height={width / 2.32} />
    </View>
  );
}
const color: Record<AtlasOrbState, string> = {
  idle: "#5B2A63",
  listening: "#68C4FF",
  thinking: "#5B2A63",
  speaking: "#68C4FF",
  working: "#5B2A63",
  held: "#65626D",
  recording: "#E23D28",
  alerting: "#FF8A3D",
  muted: "#65626D",
  overnight: "#5B2A63",
  verifying: "#5B2A63",
  undo: "#FF8A3D",
  done: "#68C4FF",
};
const dots = orbDots({ level: "small", gather: 1 });
export const Orb = memo(function Orb({
  size = 26,
  monochrome,
  state = "idle",
}: {
  size?: number;
  monochrome?: boolean;
  state?: AtlasOrbState;
}) {
  const { dark } = useColors();
  const mono = monochrome ?? dark;
  const [pulse] = useState(() => new Animated.Value(0));
  useEffect(() => {
    if (size < 64 || state === "held" || state === "muted") return;
    const duration = state === "idle" ? 2100 : 880;
    const step = (toValue: number) =>
      Animated.timing(pulse, {
        toValue,
        duration,
        easing: Easing.inOut(Easing.sin),
        useNativeDriver: Platform.OS === "ios",
      });
    const animation = Animated.loop(Animated.sequence([step(1), step(0)]));
    let mounted = true;
    const motion = (reduce: boolean) => {
      if (!mounted) return;
      animation.stop();
      pulse.setValue(0);
      if (!reduce) {
        animation.reset();
        animation.start();
      }
    };
    void AccessibilityInfo.isReduceMotionEnabled().then(motion);
    const listener = AccessibilityInfo.addEventListener(
      "reduceMotionChanged",
      motion,
    );
    return () => {
      mounted = false;
      listener.remove();
      animation.stop();
    };
  }, [state, size, pulse]);
  return (
    <Animated.View
      pointerEvents="none"
      style={{
        width: size,
        height: size,
        transform: [
          {
            scale: pulse.interpolate({
              inputRange: [0, 1],
              outputRange: [1, 1.04],
            }),
          },
        ],
      }}
    >
      <Svg width={size} height={size} viewBox="-1.12 -1.12 2.24 2.24">
        {dots.map(({ x, y, r, role, u }, i) => (
          <Circle
            key={i}
            cx={x}
            cy={-y}
            r={r}
            fill={
              mono
                ? "#EDEBF0"
                : role === "ink"
                  ? "#121117"
                  : state === "idle"
                    ? u < 0.33
                      ? "#5B2A63"
                      : u < 0.66
                        ? "#68C4FF"
                        : "#FF8A3D"
                    : color[state]
            }
          />
        ))}
      </Svg>
    </Animated.View>
  );
});
