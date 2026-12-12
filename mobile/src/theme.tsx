import React, { createContext, useContext, useState } from "react";
import { useColorScheme } from "react-native";
import { StatusBar } from "expo-status-bar";

export type Appearance = "system" | "light" | "dark" | "obsidian";
const paper = {
  bg: "#FFFFFF",
  surface: "#FFFFFF",
  fill: "#F3F2F4",
  line: "#E2E0E6",
  ink: "#121117",
  secondary: "#3F3D46",
  muted: "#65626D",
  error: "#B3281D",
  dark: false,
};
const dark = {
  bg: "#121117",
  surface: "#181720",
  fill: "#222129",
  line: "#34323C",
  ink: "#EDEBF0",
  secondary: "#C9C6D0",
  muted: "#A4A1AD",
  error: "#FF8475",
  dark: true,
};
const obsidian = {
  ...dark,
  bg: "#09090D",
  surface: "#121117",
  fill: "#181720",
  line: "#272531",
};
export const palettes = { light: paper, dark, obsidian };
const Theme = createContext({
  colors: paper,
  appearance: "system" as Appearance,
  change: (_: Appearance) => {},
});
export function ThemeProvider({
  children,
  initial = "system",
  save,
}: {
  children: React.ReactNode;
  initial?: Appearance;
  save?: (value: Appearance) => void;
}) {
  const [appearance, set] = useState(initial);
  const system = useColorScheme();
  const colors =
    palettes[
      appearance === "system"
        ? system === "dark"
          ? "dark"
          : "light"
        : appearance
    ];
  return (
    <Theme.Provider
      value={{
        colors,
        appearance,
        change: (value) => {
          set(value);
          save?.(value);
        },
      }}
    >
      <StatusBar style={colors.dark ? "light" : "dark"} />
      {children}
    </Theme.Provider>
  );
}
export const useTheme = () => useContext(Theme);
export const useColors = () => useTheme().colors;
