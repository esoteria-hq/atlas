import { SafeAreaView } from "react-native-safe-area-context";
import {
  useEffect,
  useState,
  useRef,
  useContext,
  createContext,
  type ReactNode,
} from "react";
import {
  AppState,
  Keyboard,
  Modal,
  Platform,
  StyleSheet,
  View,
} from "react-native";
import { authenticateAsync } from "expo-local-authentication";
import { LockKeyhole } from "lucide-react-native";
import type { Storage } from "./cache";
import { guard, presentation } from "./lock";
import { useColors } from "./theme";
import { Button, Label, Row } from "./ui";
import { Lockup } from "./brand";

const ScreenLock = createContext({
  sheet: presentation(false, false),
  enabled: false,
  busy: false,
  error: "",
  toggle: () => {},
});
export function useSheetVisibility() {
  return useContext(ScreenLock).sheet;
}

// Native sheets sit above the root privacy screen and can obscure its unlock button.
export function PrivateSheet({
  children,
  close,
}: {
  children: ReactNode;
  close: () => void;
}) {
  const sheet = useSheetVisibility();
  const c = useColors();
  if (sheet === "dismissed") return null;
  const covered = sheet === "covered";
  return (
    <Modal
      visible
      animationType={covered ? "none" : "slide"}
      onRequestClose={close}
    >
      <SafeAreaView
        edges={["bottom"]}
        style={{ flex: 1, backgroundColor: c.bg }}
      >
        <View
          accessibilityElementsHidden={covered}
          pointerEvents={covered ? "none" : "auto"}
          style={{ flex: 1, opacity: covered ? 0 : 1 }}
        >
          {children}
        </View>
      </SafeAreaView>
    </Modal>
  );
}
export function LockSetting() {
  const { enabled, busy, error, toggle } = useContext(ScreenLock);
  if (Platform.OS !== "ios") return null;
  return (
    <View style={{ gap: 8 }}>
      <Row
        icon={LockKeyhole}
        title="Lock Atlas on this iPhone"
        detail={
          enabled
            ? "Unlock with Face ID, Touch ID or your passcode each time you return."
            : "Require device authentication when you return to Atlas."
        }
      />
      <Button
        title={enabled ? "Turn off app lock" : "Turn on app lock"}
        busy={busy}
        onPress={toggle}
      />
      {!!error && <Label tone="error">{error}</Label>}
    </View>
  );
}
export function PrivacyScreen({
  storage,
  children,
}: {
  storage: Storage;
  children: ReactNode;
}) {
  const c = useColors();
  const [lock] = useState(() =>
    guard(Platform.OS === "ios" && storage.get("appLock") === "on"),
  );
  const [locked, set] = useState(lock.locked);
  const [covered, cover] = useState(
    Platform.OS === "ios" && AppState.currentState !== "active",
  );
  const [error, fail] = useState("");
  const [busy, wait] = useState(false);
  const checking = useRef(false);
  useEffect(() => {
    if (Platform.OS !== "ios") return;
    cover(AppState.currentState !== "active");
    const listener = AppState.addEventListener("change", (state) => {
      cover(state !== "active");
      if (state === "background") {
        Keyboard.dismiss();
        lock.background();
        set(lock.locked());
        fail("");
      }
    });
    return () => listener.remove();
  }, [lock]);
  async function unlock(next: boolean) {
    if (checking.current) return;
    checking.current = true;
    wait(true);
    fail("");
    try {
      const ok = await lock.authorize(
        async () =>
          (
            await authenticateAsync({
              promptMessage: "Unlock Atlas",
              cancelLabel: "Cancel",
              fallbackLabel: "Use passcode",
              requireConfirmation: true,
            })
          ).success,
        next,
      );
      if (ok) {
        storage.set("appLock", next ? "on" : null);
        set(false);
      } else fail("Authentication wasn’t completed.");
    } catch {
      fail("Check your iPhone passcode and try again.");
    } finally {
      checking.current = false;
      wait(false);
    }
  }
  return (
    <ScreenLock.Provider
      value={{
        sheet: presentation(locked, covered),
        enabled: lock.enabled(),
        busy,
        error,
        toggle: () => void unlock(!lock.enabled()),
      }}
    >
      {lock.started() && (
        <View
          style={{ flex: 1 }}
          pointerEvents={locked || covered ? "none" : "auto"}
          accessibilityElementsHidden={locked || covered}
        >
          {children}
        </View>
      )}
      {locked && (
        <View
          accessibilityViewIsModal
          style={{
            ...StyleSheet.absoluteFill,
            padding: 28,
            gap: 20,
            alignItems: "center",
            justifyContent: "center",
            backgroundColor: c.bg,
          }}
        >
          <Lockup width={105} />
          <Button
            primary
            icon={LockKeyhole}
            title="Unlock Atlas"
            busy={busy}
            onPress={() => void unlock(true)}
          />
          {!!error && <Label tone="muted">{error}</Label>}
        </View>
      )}
      {covered && (
        <View
          accessibilityViewIsModal
          style={[
            StyleSheet.absoluteFill,
            {
              backgroundColor: c.bg,
              alignItems: "center",
              justifyContent: "center",
            },
          ]}
        >
          <Lockup />
        </View>
      )}
    </ScreenLock.Provider>
  );
}
