import { useFonts } from "expo-font";
import { PrivacyScreen } from "../src/privacy";
import { useState } from "react";
import { Stack } from "expo-router";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { openStorage } from "../src/storage";
import { AccountsProvider } from "../src/accounts";
import { ThemeProvider, useColors } from "../src/theme";
import { Button, Page, Label } from "../src/ui";

function unlock() {
  try {
    return openStorage();
  } catch {
    return null;
  }
}
function Screens() {
  const c = useColors();
  return (
    <Stack
      screenOptions={{
        headerShown: false,
        statusBarStyle: c.dark ? "light" : "dark",
        contentStyle: { backgroundColor: c.bg },
      }}
    />
  );
}
export default function Root() {
  const [storage, set] = useState(unlock);
  const [ready, error] = useFonts({
    AtlasRegular: require("../../desktop/src/renderer/assets/fonts/hanken-grotesk-400.woff2"),
    AtlasMedium: require("../../desktop/src/renderer/assets/fonts/hanken-grotesk-500.woff2"),
    AtlasBold: require("../../desktop/src/renderer/assets/fonts/hanken-grotesk-700.woff2"),
  });
  if (!ready && !error) return null;
  const saved = storage?.get("appearance");
  return (
    <SafeAreaProvider>
      <ThemeProvider
        initial={
          saved === "light" || saved === "dark" || saved === "obsidian"
            ? saved
            : "system"
        }
        save={(value) => storage?.set("appearance", value)}
      >
        {storage ? (
          <PrivacyScreen storage={storage}>
            <AccountsProvider storage={storage}>
              <Screens />
            </AccountsProvider>
          </PrivacyScreen>
        ) : (
          <Page title="Atlas">
            <Label>
              Unlock this iPhone to open Atlas. If this keeps happening, check
              your installation.
            </Label>
            <Button title="Try again" onPress={() => set(unlock())} />
          </Page>
        )}
      </ThemeProvider>
    </SafeAreaProvider>
  );
}
